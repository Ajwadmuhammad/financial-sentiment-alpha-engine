"""Loughran-McDonald Financial Sentiment Dictionary Classifier.

Computes exact word counts and normalized sentiment scores according to the
official Loughran-McDonald Master Dictionary (1993-2025 update from Notre Dame SRAF).

Categories computed:
- Positive (347 words)
- Negative (2,345 words)
- Uncertainty (297 words)
- Litigious (903 words)
- Constraining (184 words)
- Complexity (53 words)

Sentiment Score Formula:
  lm_sentiment_score = (Positive - Negative) / (Positive + Negative + 1e-6)
  bounded strictly in [-1.0, 1.0].
"""

import csv
import re
from pathlib import Path
from typing import Dict, Optional, Set

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger


class LoughranMcDonaldClassifier:
    """Official Loughran-McDonald financial dictionary classifier."""

    def __init__(self, config: Optional[AppConfig] = None, dictionary_path: Optional[Path] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("loughran_mcdonald", config=self.config)

        if dictionary_path is None:
            self.dict_path = self.config.storage.cache_path / "Loughran-McDonald_MasterDictionary_1993-2025.csv"
        else:
            self.dict_path = dictionary_path

        self.categories: Dict[str, Set[str]] = {
            "Positive": set(),
            "Negative": set(),
            "Uncertainty": set(),
            "Litigious": set(),
            "Constraining": set(),
            "Complexity": set()
        }
        self.is_loaded = False
        self._load_dictionary()

    def _load_dictionary(self):
        """Loads dictionary categories from CSV."""
        if not self.dict_path.exists():
            self.logger.warning(f"Loughran-McDonald CSV not found at {self.dict_path}")
            return

        try:
            with open(self.dict_path, "r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    word = row.get("Word", "").strip().upper()
                    if not word:
                        continue
                    for cat in self.categories.keys():
                        val = row.get(cat)
                        if val and int(val) > 0:
                            self.categories[cat].add(word)

            self.is_loaded = True
            stats = {k: len(v) for k, v in self.categories.items()}
            self.logger.info(f"Loaded Loughran-McDonald dictionary categories: {stats}")
        except Exception as e:
            self.logger.error(f"Failed to load Loughran-McDonald dictionary: {e}")

    def tokenize(self, text: str) -> list[str]:
        """Simple alphabetical word tokenizer."""
        if not text:
            return []
        return re.findall(r"\b[A-Za-z]+\b", text.upper())

    def classify_text(self, text: str) -> Dict[str, float]:
        """Computes dictionary word counts and the normalized LM sentiment score."""
        tokens = self.tokenize(text)
        total_words = len(tokens)

        counts = {
            "lm_positive_count": 0,
            "lm_negative_count": 0,
            "lm_uncertainty_count": 0,
            "lm_litigious_count": 0,
            "lm_constraining_count": 0,
            "lm_complexity_count": 0,
            "lm_superfluous_count": 0,  # Unofficial/null in 1993-2025 master dictionary
            "lm_sentiment_score": 0.0,
            "total_words": total_words
        }

        if not self.is_loaded or total_words == 0:
            return counts

        pos_set = self.categories["Positive"]
        neg_set = self.categories["Negative"]
        unc_set = self.categories["Uncertainty"]
        lit_set = self.categories["Litigious"]
        con_set = self.categories["Constraining"]
        com_set = self.categories["Complexity"]

        pos = sum(1 for w in tokens if w in pos_set)
        neg = sum(1 for w in tokens if w in neg_set)
        unc = sum(1 for w in tokens if w in unc_set)
        lit = sum(1 for w in tokens if w in lit_set)
        con = sum(1 for w in tokens if w in con_set)
        com = sum(1 for w in tokens if w in com_set)

        # Standard financial literature polarity score: (Pos - Neg) / (Pos + Neg + epsilon)
        denom = pos + neg
        score = (pos - neg) / (denom + 1e-6) if denom > 0 else 0.0

        counts["lm_positive_count"] = pos
        counts["lm_negative_count"] = neg
        counts["lm_uncertainty_count"] = unc
        counts["lm_litigious_count"] = lit
        counts["lm_constraining_count"] = con
        counts["lm_complexity_count"] = com
        counts["lm_sentiment_score"] = round(float(score), 4)

        return counts
