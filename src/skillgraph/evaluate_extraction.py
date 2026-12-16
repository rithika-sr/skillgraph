"""Score skill extraction on the TECH benchmark.

    python -m skillgraph.evaluate_extraction --split validation           # embedding variants
    python -m skillgraph.evaluate_extraction --split validation --llm     # + extract and rerank
    python -m skillgraph.evaluate_extraction --split test --llm --final   # the chosen setup, once

Metrics, averaged over sentences that have at least one ESCO label:
  RP@K   R-precision at K: correct skills in the top K / min(K, number of gold skills)
  MRR    1 / rank of the first correct skill
For the reranker's own choice (the skills it says the sentence asks for):
  precision, recall and F1 over all (sentence, skill) pairs.

Development happens on the validation split; the test split is run once,
with the setup chosen on validation, and its numbers go in the README.
"""

from __future__ import annotations

import argparse
import json
import time

from .config import BUILD
from .skill_index import Example, SkillIndex, load_skills, load_split


def rp_at_k(ranked: list[str], gold: set[str], k: int) -> float:
    """R-precision at k: gold skills in the top k divided by min(k, number of gold skills)."""
    return len(set(ranked[:k]) & gold) / min(k, len(gold))


def reciprocal_rank(ranked: list[str], gold: set[str]) -> float:
    """1 / rank of the first gold skill in ranked, or 0.0 if none appears."""
    for n, label in enumerate(ranked, 1):
        if label in gold:
            return 1.0 / n
    return 0.0


def score_rankings(examples: list[Example], rankings: list[list[str]]) -> dict:
    """Average RP@1, RP@5, RP@10 and MRR of one ranking per example."""
    n = len(examples)
    return {
        "sentences": n,
        "RP@1": sum(rp_at_k(r, e.gold, 1) for e, r in zip(examples, rankings)) / n,
        "RP@5": sum(rp_at_k(r, e.gold, 5) for e, r in zip(examples, rankings)) / n,
        "RP@10": sum(rp_at_k(r, e.gold, 10) for e, r in zip(examples, rankings)) / n,
        "MRR": sum(reciprocal_rank(r, e.gold) for e, r in zip(examples, rankings)) / n,
    }


def score_sets(examples: list[Example], chosen: list[list[str]]) -> dict:
    """Micro precision, recall and F1 of the chosen skill sets against gold, with the counts."""
    tp = sum(len(set(c) & e.gold) for e, c in zip(examples, chosen))
    predicted = sum(len(set(c)) for c in chosen)
    gold = sum(len(e.gold) for e in examples)
    p = tp / predicted if predicted else 0.0
    r = tp / gold if gold else 0.0
    return {
        "precision": p,
        "recall": r,
        "F1": 2 * p * r / (p + r) if p + r else 0.0,
        "predicted": predicted,
        "gold": gold,
    }


def _round(d: dict) -> dict:
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in d.items()}


def main() -> None:
    """Score embedding (and with --llm, extract and rerank) methods; write build/extraction_<split>.json."""
    from . import extraction

    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="validation", choices=["validation", "test"])
    ap.add_argument("--llm", action="store_true", help="also run extract and rerank with the local LLM")
    ap.add_argument("--final", action="store_true", help="only the setup chosen on validation")
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--embed", default="bge:label", help="embedding for the LLM methods, model:variant")
    args = ap.parse_args()

    examples = load_split(args.split)
    skills = load_skills()
    sentences = [e.sentence for e in examples]
    results: dict = {"split": args.split, "sentences": len(examples)}
    indexes: dict[str, SkillIndex] = {}

    def index(spec: str) -> SkillIndex:
        if spec not in indexes:
            model, variant = spec.split(":")
            indexes[spec] = SkillIndex(skills, model, variant)
        return indexes[spec]

    def labels(idx: SkillIndex, ranking: list[int]) -> list[str]:
        return [idx.normed[i] for i in ranking]

    specs = (
        [args.embed] if args.final else ["minilm:label", "minilm:label_desc", "bge:label", "bge:label_desc"]
    )
    for spec in specs:
        idx = index(spec)
        start = time.perf_counter()
        ranks = [labels(idx, r) for r in extraction.embed_rank(idx, sentences)]
        results[f"embed {spec}"] = _round(
            dict(score_rankings(examples, ranks), seconds=round(time.perf_counter() - start, 1))
        )
        print(f"embed {spec}: {results[f'embed {spec}']}", flush=True)

    if args.llm:
        idx = index(args.embed)
        llm = extraction.Ollama(args.model)
        start = time.perf_counter()
        ranks = [labels(idx, extraction.extract_rank(idx, llm, s)) for s in sentences]
        results[f"extract {args.model} + {args.embed}"] = _round(
            dict(score_rankings(examples, ranks), seconds=round(time.perf_counter() - start, 1))
        )
        print(f"extract: {results[f'extract {args.model} + {args.embed}']}", flush=True)

        start = time.perf_counter()
        out = [extraction.rerank_rank(idx, llm, s) for s in sentences]
        ranks = [labels(idx, r) for r, _ in out]
        chosen = [labels(idx, c) for _, c in out]
        key = f"rerank {args.model} + {args.embed}"
        results[key] = _round(
            dict(score_rankings(examples, ranks), seconds=round(time.perf_counter() - start, 1))
        )
        results[key + " (chosen set)"] = _round(score_sets(examples, chosen))
        print(f"rerank: {results[key]}\nchosen set: {results[key + ' (chosen set)']}", flush=True)
        results["llm_calls_made"] = llm.calls

    BUILD.mkdir(parents=True, exist_ok=True)
    out_path = BUILD / f"extraction_{args.split}{'_final' if args.final else ''}.json"
    out_path.write_text(json.dumps(results, indent=2))
    print(f"-> {out_path}")


if __name__ == "__main__":
    main()
