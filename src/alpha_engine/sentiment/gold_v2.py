"""Gold v2 sentiment engine (SRS FR-10, FR-11, FR-12; Phase 4R Stage C).

Scores real financial text from Silver and writes ``gold/sentiment/gold_sentiment_v2.parquet``
(Gold v1 is never modified). One row per scored text unit:

  * SEC sections (silver_sec_documents): mdna, risk_factors, earnings_press_release, full_text
  * Financial news headlines (silver_financial_news) with link_status == "validated" (FR-08)
  * news_summary (added 2026-11-28, exploratory): the publisher summary of a validated headline where the
    source provides one (Finnhub). Summaries that merely repeat the headline are skipped. Kept in its own
    signal group so the pre-declared primary strategy is unchanged.

Scoring policy (CPU budget, NFR-01):
  * Loughran-McDonald on every unit (fast, full text).
  * FinBERT on headlines, earnings press releases and MD&A. 8-K full text, 10-K/10-Q full text
    and Risk Factors are LM-only (very long boilerplate-heavy text; FinBERT cost ~hours each pass).
    Units not scored by FinBERT have NaN FinBERT columns (missing is never zero).
  * Long texts: token-based windows of <= 510 tokens (no overlap); document probabilities are the
    token-weighted mean of window probabilities (FR-10). n_chunks / n_tokens are stored.

Missing data: LM tone is NaN when a text has no LM positive/negative words (no evidence), not 0.

Provenance: model name + Hugging Face revision hash + precision, LM dictionary SHA-256,
extractor/scorer versions, text source, word count, licence, timestamps and PIT dates.
Results are cached per (text hash, model config) under cache/sentiment_v2/, so runs resume.
"""

import gzip
import hashlib
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.sentiment.loughran_mcdonald import LoughranMcDonaldClassifier
from alpha_engine.utils.logging import setup_logger

SCORER_VERSION = "gold_v2-1.0"
MODEL_NAME = "ProsusAI/finbert"
# 8-K full text is LM-only: mostly legal/cover boilerplate, and the earnings content is already scored
# through the EX-99.1 press releases. Measured cost would have added ~2.3 CPU-hours (5,513 windows).
FINBERT_SECTIONS = {"headline", "news_summary", "earnings_press_release", "mdna"}
SHORT_UNITS = {"headline", "news_summary"}  # batch path (one window each)
SHORT_MAX_CHARS = 2000                      # longer summaries go through the chunked long path
LABELS = ["positive", "negative", "neutral"]  # ProsusAI/finbert id2label order (verified)
MAX_TOKENS = 510
# CPU budget (benchmarked fp32 ~1.4-1.8 s per window on the i3-6006U): at most this many windows are
# scored per document, chosen as an evenly spaced systematic sample across the whole document.
# LM always reads the full text. Coverage is recorded per row (n_chunks_scored / n_chunks).
# Dynamic INT8 quantisation was benchmarked and REJECTED (46% label agreement with fp32;
# reports/benchmarks/finbert_precision_benchmark.json); fp32 is used.
MAX_WINDOWS_PER_DOC = 6
# Item 2.02 8-K cover documents carry no narrative (the content is the EX-99.1 press release, scored
# separately), so FinBERT on 8-K full text is limited to non-earnings 8-Ks.


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hf_revision(model_name: str = MODEL_NAME) -> Optional[str]:
    ref = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{model_name.replace('/', '--')}" / "refs" / "main"
    return ref.read_text().strip() if ref.exists() else None


class FinBertLongScorer:
    """FinBERT with token-window chunking and token-weighted aggregation (CPU, <= 2 threads)."""

    def __init__(self, quantized: bool = False, threads: int = 2, batch_size: int = 8):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        torch.set_num_threads(max(1, min(threads, 2)))
        self.torch = torch
        # Prefer the local Hugging Face cache (offline, reproducible, and immune to Hub outages);
        # fall back to the Hub only if the model has never been downloaded.
        try:
            self.tok = AutoTokenizer.from_pretrained(MODEL_NAME, local_files_only=True)
            model = AutoModelForSequenceClassification.from_pretrained(MODEL_NAME, local_files_only=True)
        except OSError:
            self.tok = AutoTokenizer.from_pretrained(MODEL_NAME)
            model = AutoModelForSequenceClassification.from_pretrained(MODEL_NAME)
        model.eval()
        if model.config.id2label and [model.config.id2label[i].lower() for i in range(3)] != LABELS:
            raise RuntimeError(f"Unexpected FinBERT label order: {model.config.id2label}")
        if quantized:
            model = torch.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
        self.model = model
        self.quantized = quantized
        self.batch_size = batch_size
        self.precision = "int8_dynamic" if quantized else "fp32"

    def windows(self, text: str) -> List[List[int]]:
        ids = self.tok(text, add_special_tokens=False, truncation=False)["input_ids"]
        return [ids[i:i + MAX_TOKENS] for i in range(0, len(ids), MAX_TOKENS)] if ids else []

    def _infer(self, windows: List[List[int]]) -> np.ndarray:
        cls, sep, pad = self.tok.cls_token_id, self.tok.sep_token_id, self.tok.pad_token_id
        out = []
        for b in range(0, len(windows), self.batch_size):
            batch = [[cls] + w + [sep] for w in windows[b:b + self.batch_size]]
            L = max(len(x) for x in batch)
            ids = self.torch.tensor([x + [pad] * (L - len(x)) for x in batch])
            mask = self.torch.tensor([[1] * len(x) + [0] * (L - len(x)) for x in batch])
            with self.torch.no_grad():
                logits = self.model(input_ids=ids, attention_mask=mask).logits
            out.append(self.torch.softmax(logits, dim=-1).numpy())
        return np.vstack(out)

    def score(self, text: str) -> Dict:
        wins = self.windows(text)
        if not wins:
            return {"finbert_positive": np.nan, "finbert_negative": np.nan, "finbert_neutral": np.nan,
                    "n_tokens": 0, "n_chunks": 0, "n_chunks_scored": 0, "finbert_coverage": np.nan}
        total_tokens, total = sum(len(x) for x in wins), len(wins)
        if total > MAX_WINDOWS_PER_DOC:
            idx = np.unique(np.linspace(0, total - 1, MAX_WINDOWS_PER_DOC).round().astype(int))
            wins = [wins[i] for i in idx]
        probs = self._infer(wins)
        w = np.array([len(x) for x in wins], dtype=float)
        p = (probs * w[:, None]).sum(axis=0) / w.sum()
        return {"finbert_positive": float(p[0]), "finbert_negative": float(p[1]), "finbert_neutral": float(p[2]),
                "n_tokens": int(total_tokens), "n_chunks": total, "n_chunks_scored": len(wins),
                "finbert_coverage": len(wins) / total}

    def score_many_short(self, texts: List[str]) -> List[Dict]:
        """Batch path for short texts (headlines): one window each, truncated at 510 tokens."""
        wins = [self.windows(t)[:1] or [[]] for t in texts]
        flat = [w[0] for w in wins]
        res = []
        probs = self._infer([f for f in flat]) if flat else np.zeros((0, 3))
        for f, p in zip(flat, probs):
            res.append({"finbert_positive": float(p[0]), "finbert_negative": float(p[1]),
                        "finbert_neutral": float(p[2]), "n_tokens": len(f), "n_chunks": 1,
                        "n_chunks_scored": 1, "finbert_coverage": 1.0})
        return res


def lm_measures(lm: LoughranMcDonaldClassifier, text: str) -> Dict:
    r = lm.classify_text(text)
    n = r["total_words"]
    pos, neg = r["lm_positive_count"], r["lm_negative_count"]
    out = {"word_count": n, "lm_positive_count": pos, "lm_negative_count": neg,
           "lm_uncertainty_count": r["lm_uncertainty_count"], "lm_litigious_count": r["lm_litigious_count"],
           "lm_constraining_count": r["lm_constraining_count"], "lm_complexity_count": r["lm_complexity_count"]}
    for k in ["positive", "negative", "uncertainty", "litigious", "constraining", "complexity"]:
        out[f"lm_{k}_pct"] = (100.0 * out[f"lm_{k}_count"] / n) if n else np.nan
    # tone: NaN when there is no polarity evidence (missing is not neutral)
    out["lm_tone"] = (pos - neg) / (pos + neg) if (pos + neg) > 0 else np.nan
    out["lm_net_per_1000_words"] = 1000.0 * (pos - neg) / n if n else np.nan
    return out


class GoldV2Builder:
    def __init__(self, config: Optional[AppConfig] = None, quantized: Optional[bool] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("gold_v2", config=self.config)
        self.silver = self.config.storage.silver_path
        self.out_dir = self.config.storage.gold_path / "sentiment"
        self.cache_dir = self.config.storage.cache_path / "sentiment_v2"
        self.quantized = self.config.hardware.quantization_enabled if quantized is None else quantized
        self.lm = LoughranMcDonaldClassifier(self.config)
        if not self.lm.is_loaded:
            raise RuntimeError(f"Loughran-McDonald dictionary missing at {self.lm.dict_path}")
        self._finbert: Optional[FinBertLongScorer] = None

    @property
    def finbert(self) -> FinBertLongScorer:
        if self._finbert is None:
            self._finbert = FinBertLongScorer(quantized=self.quantized,
                                              threads=self.config.hardware.max_worker_threads)
        return self._finbert

    # ------------------------------------------------------------------ units
    def text_units(self) -> pd.DataFrame:
        docs = pd.read_parquet(self.silver / "silver_sec_documents.parquet")
        docs = docs[docs["form"].isin(["10-K", "10-Q", "8-K"])].copy()
        docs["unit_type"] = np.where((docs["section"] == "full_text") & (docs["form"] == "8-K"), "full_text_8k",
                                     docs["section"])
        sec = pd.DataFrame({
            "unit_id": docs["document_id"], "source": "SEC_EDGAR", "ticker": docs["ticker"],
            "unit_type": docs["unit_type"], "form": docs["form"], "items": docs["items"],
            "document_nature": docs["document_nature"], "accession_number": docs["accession_number"],
            "document_ref": docs["bronze_path"], "published_at_utc": docs["acceptance_timestamp_utc"],
            "actionable_trading_date": docs["actionable_trading_date"],
            "timestamp_precision": docs["timestamp_precision"], "period_tag": docs["period_tag"],
            "link_status": "validated", "licence": "public domain (SEC EDGAR)",
            "extractor_version": docs["extractor_version"], "text": docs["text"]})
        news = pd.read_parquet(self.silver / "silver_financial_news.parquet")
        news = news[news["link_status"] == "validated"]
        nw = pd.DataFrame({
            "unit_id": news["silver_hash"], "source": news["source"], "ticker": news["ticker"],
            "unit_type": "headline", "form": None, "items": None, "document_nature": "news_headline",
            "accession_number": None, "document_ref": news["document_url"],
            "published_at_utc": news["publication_timestamp_utc"],
            "actionable_trading_date": news["actionable_trading_date"],
            "timestamp_precision": news["timestamp_precision"], "period_tag": news["period_tag"],
            "link_status": news["link_status"], "licence": news.get("licence"),
            "extractor_version": None, "text": news["headline"]})
        # nw keeps the news index, so the summary units can reuse its metadata rows
        summ = news.assign(summary=news["summary"] if "summary" in news.columns else None)
        summ = summ[summ["summary"].notna()]
        summ = summ[summ["summary"].str.strip().str.lower() != summ["headline"].str.strip().str.lower()]
        sm = nw.loc[summ.index].copy()
        sm["unit_id"] = summ["silver_hash"] + ":summary"
        sm["unit_type"] = "news_summary"
        sm["document_nature"] = "news_summary"
        sm["text"] = summ["summary"]
        units = pd.concat([sec, nw, sm], ignore_index=True)
        units = units[units["period_tag"].isin(["historical_research_2019_2025", "extended_2026"])]
        units = units[units["actionable_trading_date"].notna() & units["text"].str.strip().astype(bool)]
        units["text_sha256"] = units["text"].map(sha256_text)
        return units.reset_index(drop=True)

    # ------------------------------------------------------------------ cache
    def _cache_path(self, text_sha: str) -> Path:
        tag = f"{SCORER_VERSION}.{'int8' if self.quantized else 'fp32'}"
        return self.cache_dir / text_sha[:2] / f"{text_sha}.{tag}.json.gz"

    def _cached(self, text_sha: str) -> Optional[Dict]:
        p = self._cache_path(text_sha)
        if p.exists():
            try:
                with gzip.open(p, "rt", encoding="utf-8") as fh:
                    return json.load(fh)
            except (OSError, EOFError, ValueError) as e:
                # e.g. a zero-filled file left by a power loss / hard stop. The cache is derived data:
                # keep the bad file aside (never deleted) and re-score the text.
                bad = p.with_name(p.name + ".corrupt")
                p.replace(bad)
                self.logger.warning(f"unreadable cache entry moved to {bad.name} ({type(e).__name__}); re-scoring")
        return None

    def _store(self, text_sha: str, res: Dict) -> None:
        p = self._cache_path(text_sha)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".partial")
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(res, fh)
        tmp.replace(p)

    # ------------------------------------------------------------------ build
    def score_units(self, units: pd.DataFrame, max_seconds: Optional[float] = None) -> Dict[str, int]:
        """Scores uncached units (resumable). Returns counts. Stops cleanly after max_seconds."""
        t0 = time.time()
        stats = {"cached": 0, "scored": 0, "remaining": 0}
        todo = units.drop_duplicates("text_sha256")
        # headlines in batches first (fast), then long documents shortest-first
        heads = todo[todo["unit_type"].isin(SHORT_UNITS) & (todo["text"].str.len() <= SHORT_MAX_CHARS)]
        pending = [r for r in heads.itertuples(index=False) if self._cached(r.text_sha256) is None]
        stats["cached"] += len(heads) - len(pending)
        for b in range(0, len(pending), 64):
            batch = pending[b:b + 64]
            fb = self.finbert.score_many_short([r.text for r in batch])
            for r, f in zip(batch, fb):
                self._store(r.text_sha256, {**lm_measures(self.lm, r.text), **f, "finbert_scored": True})
            stats["scored"] += len(batch)
        longs = todo[~todo.index.isin(heads.index)].assign(_len=lambda d: d["text"].str.len()).sort_values("_len")
        for i, r in enumerate(longs.itertuples(index=False)):
            if self._cached(r.text_sha256) is not None:
                stats["cached"] += 1
                continue
            if max_seconds is not None and time.time() - t0 > max_seconds:
                stats["remaining"] += 1
                continue
            res = lm_measures(self.lm, r.text)
            if r.unit_type in FINBERT_SECTIONS and not (r.unit_type == "full_text_8k" and "2.02" in str(r.items)):
                res.update(self.finbert.score(r.text), finbert_scored=True)
            else:
                res.update(finbert_positive=np.nan, finbert_negative=np.nan, finbert_neutral=np.nan,
                           n_tokens=None, n_chunks=0, n_chunks_scored=0, finbert_coverage=np.nan,
                           finbert_scored=False)
            self._store(r.text_sha256, res)
            stats["scored"] += 1
            if stats["scored"] % 50 == 0:
                self.logger.info(f"scored {stats['scored']} long units ({time.time() - t0:.0f}s)")
        return stats

    def assemble(self, units: pd.DataFrame) -> pd.DataFrame:
        rows = []
        for r in units.itertuples(index=False):
            res = self._cached(r.text_sha256)
            if res is None:
                continue  # unscored units are absent, never zero-filled
            rows.append({**{k: getattr(r, k) for k in units.columns if k != "text"}, **res})
        g = pd.DataFrame(rows)
        for c in ["finbert_positive", "finbert_negative", "finbert_neutral"]:
            g[c] = pd.to_numeric(g[c], errors="coerce")
        g["finbert_net"] = g["finbert_positive"] - g["finbert_negative"]
        probs = g[["finbert_positive", "finbert_negative", "finbert_neutral"]]
        g["finbert_label"] = np.where(probs.notna().all(axis=1),
                                      probs.fillna(-1).values.argmax(axis=1), -1)
        g["finbert_label"] = g["finbert_label"].map({0: "positive", 1: "negative", 2: "neutral", -1: None})
        g["model_name"] = MODEL_NAME
        g["model_revision"] = hf_revision()
        g["model_precision"] = "int8_dynamic" if self.quantized else "fp32"
        g["lm_dictionary"] = self.lm.dict_path.name
        g["lm_dictionary_sha256"] = file_sha256(self.lm.dict_path)
        g["scorer_version"] = SCORER_VERSION
        g["built_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return g.sort_values(["ticker", "actionable_trading_date", "unit_type", "unit_id"]).reset_index(drop=True)

    def build(self, max_seconds: Optional[float] = None) -> Dict:
        units = self.text_units()
        stats = self.score_units(units, max_seconds=max_seconds)
        g = self.assemble(units)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        out = self.out_dir / "gold_sentiment_v2.parquet"
        g.to_parquet(out, engine="pyarrow", index=False)
        digest = file_sha256(out)
        (out.with_suffix(".parquet.sha256")).write_text(f"{digest}  {out.name}\n", encoding="utf-8")
        manifest = {"file": out.name, "sha256": digest, "rows": len(g), "units_total": len(units),
                    "complete": len(g) == len(units), "stats": stats, "scorer_version": SCORER_VERSION,
                    "model": MODEL_NAME, "model_revision": hf_revision(),
                    "model_precision": "int8_dynamic" if self.quantized else "fp32",
                    "by_unit_type": g.groupby("unit_type").size().to_dict(),
                    "built_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        (self.out_dir / "gold_sentiment_v2_manifest.json").write_text(json.dumps(manifest, indent=2, default=str),
                                                                       encoding="utf-8")
        self.logger.info(f"Gold v2: {len(g)}/{len(units)} units -> {out.name} sha256={digest[:12]}")
        return manifest
