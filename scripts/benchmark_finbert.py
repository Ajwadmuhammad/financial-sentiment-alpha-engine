"""Benchmark FinBERT fp32 vs dynamic INT8 on real MD&A windows (NFR-01 evidence; precision choice).

Writes reports/benchmarks/finbert_precision_benchmark.json.
Usage: python scripts/benchmark_finbert.py [n_windows]
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from alpha_engine.config.settings import AppConfig  # noqa: E402
from alpha_engine.sentiment.gold_v2 import FinBertLongScorer  # noqa: E402


def main(n=48):
    cfg = AppConfig.load()
    docs = pd.read_parquet(cfg.storage.silver_path / "silver_sec_documents.parquet", columns=["section", "text", "ticker"])
    texts = docs[docs.section == "mdna"].sample(12, random_state=cfg.evaluation.seed)["text"].tolist()
    res = {}
    probs = {}
    for q in (False, True):
        s = FinBertLongScorer(quantized=q, threads=cfg.hardware.max_worker_threads)
        wins = [w for t in texts for w in s.windows(t)][:n]
        t0 = time.time()
        p = s._infer(wins)
        dt = time.time() - t0
        tokens = sum(len(w) + 2 for w in wins)
        res[s.precision] = {"windows": len(wins), "tokens": tokens, "seconds": round(dt, 2),
                            "tokens_per_second": round(tokens / dt, 1), "seconds_per_window": round(dt / len(wins), 3)}
        probs[s.precision] = p
    a, b = probs["fp32"], probs["int8_dynamic"]
    res["agreement"] = {"label_agreement": float((a.argmax(1) == b.argmax(1)).mean()),
                        "mean_abs_prob_diff": float(np.abs(a - b).mean()),
                        "net_sentiment_corr": float(np.corrcoef(a[:, 0] - a[:, 1], b[:, 0] - b[:, 1])[0, 1])}
    out = ROOT / "reports" / "benchmarks" / "finbert_precision_benchmark.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 48)
