"""ESCO skills as a search index, and the TECH skill-extraction benchmark.

The index embeds every ESCO v1.1.0 skill once (cached in data/build/) and
answers "which ESCO skills are closest to this text?" by cosine similarity.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import BUILD, RAW

SKILLS_FILE = RAW / "esco" / "esco_skills_v1.1.0.json"
BENCH_DIR = RAW / "benchmark"
NO_LABEL = {"LABEL NOT PRESENT", "UNDERSPECIFIED", ""}

# Models are chosen on the validation split only (see evaluate_extraction.py).
MODELS = {
    "minilm": {"name": "sentence-transformers/all-MiniLM-L6-v2", "query_prefix": ""},
    "bge": {
        "name": "BAAI/bge-base-en-v1.5",
        "query_prefix": "Represent this sentence for searching relevant passages: ",
    },
}


def norm(label: str) -> str:
    """Compare labels without case, punctuation or odd spaces.

    The benchmark's label list dropped some commas ("coffee tea cocoa and
    spice products"); the ESCO API keeps them. Both normalise to the same text.
    """
    text = unicodedata.normalize("NFKC", label).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def load_skills(path: Path = SKILLS_FILE) -> list[dict]:
    """The ESCO skills JSON written by download.esco_all_skills."""
    return json.loads(path.read_text())


# ---------------------------------------------------------------- benchmark


@dataclass
class Example:
    """One TECH sentence and its gold ESCO skill labels."""

    sentence: str
    gold: set[str]  # normalised ESCO labels


def load_split(split: str, bench_dir: Path = BENCH_DIR) -> list[Example]:
    """TECH sentences with at least one ESCO label, in file order.

    split is "validation" or "test". Spans marked LABEL NOT PRESENT (no ESCO
    skill fits) or UNDERSPECIFIED don't count as gold labels.
    """
    gold: dict[str, set[str]] = {}
    with open(bench_dir / f"tech_{split}_annotations.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["label"] not in NO_LABEL:
                gold.setdefault(row["sentence"], set()).add(norm(row["label"]))
    return [Example(s, g) for s, g in gold.items()]


# ---------------------------------------------------------------- index


class SkillIndex:
    """Embeddings of ESCO skills for one model and one text variant.

    variant "label"       the preferred label only
            "label_desc"  "label: description"
    """

    def __init__(self, skills: list[dict], model_key: str = "minilm", variant: str = "label"):
        from sentence_transformers import SentenceTransformer

        self.skills = skills
        self.labels = [s["label"] for s in skills]
        self.normed = [norm(lbl) for lbl in self.labels]
        self.model_key, self.variant = model_key, variant
        spec = MODELS[model_key]
        self.prefix = spec["query_prefix"]
        self.model = SentenceTransformer(spec["name"], device="cpu")
        texts = [self._doc_text(s) for s in skills]
        digest = hashlib.sha1(("\n".join(texts) + spec["name"]).encode()).hexdigest()[:12]
        cache = BUILD / "embeddings" / f"{model_key}_{variant}_{digest}.npy"
        if cache.exists():
            self.vectors = np.load(cache)
        else:
            cache.parent.mkdir(parents=True, exist_ok=True)
            self.vectors = self.model.encode(
                texts, batch_size=128, normalize_embeddings=True, show_progress_bar=False
            ).astype(np.float32)
            np.save(cache, self.vectors)

    def _doc_text(self, skill: dict) -> str:
        if self.variant == "label_desc" and skill["description"]:
            return f"{skill['label']}: {skill['description']}"
        return skill["label"]

    def encode(self, texts: list[str]) -> np.ndarray:
        """Normalised float32 embeddings of texts, with the model's query prefix added."""
        return self.model.encode(
            [self.prefix + t for t in texts],
            batch_size=64,
            normalize_embeddings=True,
            show_progress_bar=False,
        ).astype(np.float32)

    def search(self, texts: list[str], k: int = 100) -> list[list[tuple[int, float]]]:
        """Top-k (skill index, cosine) for each text, best first."""
        scores = self.encode(texts) @ self.vectors.T
        top = np.argsort(-scores, axis=1)[:, :k]
        return [[(int(i), float(scores[r, i])) for i in row] for r, row in enumerate(top)]
