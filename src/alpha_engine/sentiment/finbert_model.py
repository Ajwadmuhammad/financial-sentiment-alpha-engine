"""FinBERT Transformer Financial Sentiment Classifier (CPU-Optimized).

Classifies financial text into:
- Positive
- Negative
- Neutral
Captures class probabilities and confidence scores.
Includes:
- Bounded batch inference
- Text chunking for long documents (up to 512 tokens with overlapping strides)
- Chunk-level sentiment aggregation into document-level scores
- Content-hash memoization cache to prevent duplicate computation
"""

import hashlib
import time
from typing import Dict, List, Optional, Tuple
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger


class FinBertClassifier:
    """CPU-optimized FinBERT sentiment classifier using ProsusAI/finbert."""

    MODEL_NAME = "ProsusAI/finbert"
    VERSION = "1.0"

    def __init__(self, config: Optional[AppConfig] = None, batch_size: int = 8):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("finbert_classifier", config=self.config)
        self.batch_size = batch_size
        self.device = torch.device("cpu")
        self.tokenizer = None
        self.model = None
        self.is_loaded = False
        self._memory_cache: Dict[str, Dict] = {}

    def load_model(self):
        """Loads and prepares the FinBERT model on CPU."""
        if self.is_loaded:
            return

        self.logger.info(f"Loading {self.MODEL_NAME} on CPU...")
        t0 = time.time()
        self.tokenizer = AutoTokenizer.from_pretrained(self.MODEL_NAME)
        self.model = AutoModelForSequenceClassification.from_pretrained(self.MODEL_NAME)
        self.model.to(self.device)
        self.model.eval()
        self.is_loaded = True
        self.logger.info(f"FinBERT loaded successfully in {time.time() - t0:.2f} seconds.")

    def chunk_text(self, text: str, max_words_per_chunk: int = 150) -> List[str]:
        """Splits long text into manageable chunks for Transformer token limits."""
        if not text:
            return []
        words = text.split()
        if len(words) <= max_words_per_chunk:
            return [text]

        chunks = []
        stride = int(max_words_per_chunk * 0.8) # 20% overlap
        for i in range(0, len(words), stride):
            chunk = " ".join(words[i:i + max_words_per_chunk])
            chunks.append(chunk)
            if i + max_words_per_chunk >= len(words):
                break
        return chunks

    def classify_single(self, text: str) -> Dict[str, float]:
        """Classifies a single short text string."""
        batch_res = self.classify_batch([text])
        return batch_res[0] if batch_res else self._default_result()

    def classify_batch(self, texts: List[str]) -> List[Dict[str, float]]:
        """Classifies a batch of texts in bounded CPU chunks."""
        self.load_model()
        results: List[Dict[str, float]] = []

        # Check memory cache for already computed hashes
        uncached_indices = []
        uncached_texts = []

        for idx, text in enumerate(texts):
            if not text or not text.strip():
                results.append(self._default_result())
                continue

            thash = hashlib.sha256(text.strip().encode("utf-8")).hexdigest()
            if thash in self._memory_cache:
                results.append(self._memory_cache[thash])
            else:
                results.append(None) # Placeholder
                uncached_indices.append(idx)
                uncached_texts.append(text)

        if not uncached_texts:
            return results

        # Process uncached in mini-batches
        for b_start in range(0, len(uncached_texts), self.batch_size):
            b_texts = uncached_texts[b_start:b_start + self.batch_size]
            b_indices = uncached_indices[b_start:b_start + self.batch_size]

            inputs = self.tokenizer(
                b_texts,
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors="pt"
            )

            with torch.no_grad():
                outputs = self.model(**inputs)
                probs = torch.nn.functional.softmax(outputs.logits, dim=-1).cpu().numpy()

            for i, prob_arr in enumerate(probs):
                pos = round(float(prob_arr[0]), 4)
                neg = round(float(prob_arr[1]), 4)
                neu = round(float(prob_arr[2]), 4)

                scores = {"positive": pos, "negative": neg, "neutral": neu}
                top_label = max(scores, key=scores.get)
                confidence = scores[top_label]

                res = {
                    "finbert_positive": pos,
                    "finbert_negative": neg,
                    "finbert_neutral": neu,
                    "finbert_label": top_label,
                    "finbert_confidence": confidence
                }

                orig_idx = b_indices[i]
                results[orig_idx] = res

                # Cache
                thash = hashlib.sha256(b_texts[i].strip().encode("utf-8")).hexdigest()
                self._memory_cache[thash] = res

        return results

    def classify_long_document(self, text: str) -> Dict[str, float]:
        """Chunks a long document, infers chunk sentiments, and averages them into a document score."""
        chunks = self.chunk_text(text)
        if not chunks:
            return self._default_result()

        chunk_results = self.classify_batch(chunks)
        num_chunks = len(chunk_results)

        avg_pos = sum(c["finbert_positive"] for c in chunk_results) / num_chunks
        avg_neg = sum(c["finbert_negative"] for c in chunk_results) / num_chunks
        avg_neu = sum(c["finbert_neutral"] for c in chunk_results) / num_chunks

        scores = {"positive": avg_pos, "negative": avg_neg, "neutral": avg_neu}
        top_label = max(scores, key=scores.get)
        confidence = round(scores[top_label], 4)

        return {
            "finbert_positive": round(avg_pos, 4),
            "finbert_negative": round(avg_neg, 4),
            "finbert_neutral": round(avg_neu, 4),
            "finbert_label": top_label,
            "finbert_confidence": confidence
        }

    @staticmethod
    def _default_result() -> Dict[str, float]:
        return {
            "finbert_positive": 0.0,
            "finbert_negative": 0.0,
            "finbert_neutral": 1.0,
            "finbert_label": "neutral",
            "finbert_confidence": 1.0
        }
