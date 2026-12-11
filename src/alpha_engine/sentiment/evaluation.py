"""Sentiment model evaluation on labelled financial text (SRS FR-14) and an optional embedding-based
comparison scorer (SRS FR-13).

Benchmark: Financial PhraseBank v1.0 (Malo et al., 2014), CC BY-NC-SA 3.0, stored in
bronze/benchmarks/financial_phrasebank/. Subsets by annotator agreement (AllAgree, 75Agree, 66Agree, 50Agree).

IMPORTANT DISCLOSURE: ProsusAI/finbert was fine-tuned on Financial PhraseBank (Araci, 2019), so its
accuracy here is an IN-SAMPLE / optimistic figure, not an independent test. The LM dictionary and
the embedding model were not trained on PhraseBank; the embedding scorer is evaluated with
stratified 5-fold cross-validation (seeded).

Mappings to 3 classes:
  FinBERT : argmax label
  LM      : tone > 0 -> positive, < 0 -> negative, no polarity words (tone NaN) or 0 -> neutral
  FR-13   : logistic regression on sentence-transformers/all-MiniLM-L6-v2 embeddings (local cache)
"""

import io
import json
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from alpha_engine.config.settings import PROJECT_ROOT, AppConfig

LABELS = ["positive", "negative", "neutral"]
SUBSETS = {"AllAgree": "Sentences_AllAgree.txt", "75Agree": "Sentences_75Agree.txt",
           "66Agree": "Sentences_66Agree.txt", "50Agree": "Sentences_50Agree.txt"}


def load_phrasebank(zip_path: Path, subset: str = "AllAgree") -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as z:
        name = next(n for n in z.namelist() if n.endswith(SUBSETS[subset]))
        raw = z.read(name).decode("latin-1")
    rows = []
    for line in raw.splitlines():
        if "@" not in line:
            continue
        text, label = line.rsplit("@", 1)
        label = label.strip().lower()
        if label in LABELS:
            rows.append({"text": text.strip(), "label": label})
    return pd.DataFrame(rows)


def classification_report(y_true: List[str], y_pred: List[str]) -> Dict:
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    out = {"n": int(len(y_true)), "accuracy": float((y_true == y_pred).mean())}
    f1s = []
    for c in LABELS:
        tp = int(((y_pred == c) & (y_true == c)).sum())
        fp = int(((y_pred == c) & (y_true != c)).sum())
        fn = int(((y_pred != c) & (y_true == c)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[f"f1_{c}"] = f1
        f1s.append(f1)
    out["macro_f1"] = float(np.mean(f1s))
    out["confusion"] = {t: {p: int(((y_true == t) & (y_pred == p)).sum()) for p in LABELS} for t in LABELS}
    return out


def lm_label(tone: float) -> str:
    if tone is None or not np.isfinite(tone) or tone == 0:
        return "neutral"
    return "positive" if tone > 0 else "negative"


def embedding_cv(texts: List[str], labels: List[str], seed: int, folds: int = 5) -> Tuple[List[str], str]:
    from sentence_transformers import SentenceTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import StratifiedKFold
    model_name = "sentence-transformers/all-MiniLM-L6-v2"
    enc = SentenceTransformer(model_name, device="cpu")
    X = enc.encode(texts, batch_size=32, show_progress_bar=False, normalize_embeddings=True)
    y = np.asarray(labels)
    pred = np.empty(len(y), dtype=object)
    for tr, te in StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed).split(X, y):
        clf = LogisticRegression(max_iter=2000, random_state=seed).fit(X[tr], y[tr])
        pred[te] = clf.predict(X[te])
    return list(pred), model_name


def evaluate(config: AppConfig = None, subsets=("AllAgree", "50Agree"), include_embedding: bool = True) -> Dict:
    from alpha_engine.sentiment.gold_v2 import FinBertLongScorer, lm_measures
    from alpha_engine.sentiment.loughran_mcdonald import LoughranMcDonaldClassifier
    config = config or AppConfig.load()
    zip_path = config.storage.bronze_path / "benchmarks" / "financial_phrasebank" / "FinancialPhraseBank-v1.0.zip"
    if not zip_path.exists():
        return {"status": "unavailable", "reason": f"benchmark file not present: {zip_path}"}
    fb = FinBertLongScorer(quantized=False, threads=config.hardware.max_worker_threads)
    lm = LoughranMcDonaldClassifier(config)
    results = {"benchmark": "Financial PhraseBank v1.0 (CC BY-NC-SA 3.0)",
               "disclosure": "ProsusAI/finbert was trained on Financial PhraseBank; its scores here are in-sample "
                             "(optimistic). LM and the embedding scorer were not trained on it.",
               "subsets": {}}
    for sub in subsets:
        df = load_phrasebank(zip_path, sub)
        probs = fb.score_many_short(df["text"].tolist())
        fpred = [LABELS[int(np.argmax([p["finbert_positive"], p["finbert_negative"], p["finbert_neutral"]]))] for p in probs]
        lpred = [lm_label(lm_measures(lm, t)["lm_tone"]) for t in df["text"]]
        entry = {"finbert": classification_report(df["label"], fpred),
                 "loughran_mcdonald": classification_report(df["label"], lpred),
                 "label_distribution": df["label"].value_counts().to_dict()}
        if include_embedding:
            try:
                epred, mname = embedding_cv(df["text"].tolist(), df["label"].tolist(), config.evaluation.seed)
                entry["embedding_logreg_cv"] = {**classification_report(df["label"], epred), "model": mname,
                                                "protocol": "stratified 5-fold CV, seeded"}
            except Exception as e:  # noqa: BLE001
                entry["embedding_logreg_cv"] = {"status": "unavailable", "reason": str(e)[:200]}
        results["subsets"][sub] = entry
    out = PROJECT_ROOT / "reports" / "tables" / "model_evaluation_phrasebank.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results
