"""Where do the missed skills get lost?

    python -m skillgraph.error_analysis --split test

For every gold (sentence, skill) pair the reranker did not choose:
  not retrieved   the skill was not in the 20 candidates the LLM saw
  not selected    it was a candidate, but the LLM didn't pick it
  not in ESCO     the gold label doesn't match any ESCO v1.1.0 skill
And for every skill it chose that isn't gold, a sample to read.
Uses the cached LLM answers from evaluate_extraction, so it makes no new calls.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter

from . import extraction
from .config import BUILD
from .skill_index import SkillIndex, load_skills, load_split


def main() -> None:
    """Classify the reranker's missed and wrong skills on a split; write data/build/errors_<split>.json."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test", choices=["validation", "test"])
    ap.add_argument("--model", default="qwen2.5:7b")
    args = ap.parse_args()

    index = SkillIndex(load_skills(), "bge", "label")
    llm = extraction.Ollama(args.model)
    known = set(index.normed)
    misses: Counter = Counter()
    wrong, missed = [], []
    for e in load_split(args.split):
        phrases = extraction.extract_phrases(llm, e.sentence)
        short = {index.normed[i] for i, _ in extraction.candidates(index, e.sentence, phrases)[:20]}
        _, chosen = extraction.rerank_rank(index, llm, e.sentence)
        picked = {index.normed[i] for i in chosen}
        for g in e.gold - picked:
            kind = "not in ESCO" if g not in known else "not retrieved" if g not in short else "not selected"
            misses[kind] += 1
            missed.append({"sentence": e.sentence, "gold": g, "why": kind, "phrases": phrases})
        for p in picked - e.gold:
            wrong.append({"sentence": e.sentence, "chosen": p, "gold": sorted(e.gold)})
    report = {
        "split": args.split,
        "missed": dict(misses),
        "wrong_choices": len(wrong),
        "new_llm_calls": llm.calls,
        "sample_missed": missed[:25],
        "sample_wrong": wrong[:25],
    }
    (BUILD / f"errors_{args.split}.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in ("split", "missed", "wrong_choices", "new_llm_calls")}, indent=2))


if __name__ == "__main__":
    main()
