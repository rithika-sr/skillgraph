"""Score NL-to-SPARQL and plain RAG on the hand-written question set.

    python -m skillgraph.evaluate_qa --split dev            # all variants, for development
    python -m skillgraph.evaluate_qa --split test --final   # the chosen variant + RAG, once

An answer is the set of values in the gold query's ?answer column. A
prediction is scored against it as a set, after normalising each value:
IRIs become their labels, numbers are rounded to 2 decimals, text ignores
case and punctuation. For a SPARQL prediction, each result column is tried
and the best one counts (the model may return labels and IRIs side by side).

  accuracy  the predicted set equals the gold set (execution accuracy)
  F1        set overlap, averaged over questions (partial credit)
"""

from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import yaml

from .config import BUILD, ROOT
from .skill_index import norm

QUESTIONS = ROOT / "data" / "questions" / "questions.yaml"


def load_questions(split: str, path: Path = QUESTIONS) -> list[dict]:
    """The questions of one split (dev or test) from the YAML question set."""
    return [q for q in yaml.safe_load(path.read_text()) if q["split"] == split]


def norm_value(v) -> str:
    """Normalise an answer value for comparison.

    Booleans and yes/no become "true"/"false"; numbers (and numeric text) become
    integers or 2-decimal strings; other text goes through skill_index.norm.
    """
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() else f"{float(v):.2f}"
    text = str(v).strip()
    if text.lower() in ("true", "false", "yes", "no"):
        return {"yes": "true", "no": "false"}.get(text.lower(), text.lower())
    try:
        return norm_value(float(text))
    except ValueError:
        return norm(text)


def answer_set(values, labels: dict[str, str] | None = None) -> set[str]:
    """Normalised set of values, replacing IRIs with labels where known and dropping None."""
    labels = labels or {}
    return {norm_value(labels.get(v, v) if isinstance(v, str) else v) for v in values if v is not None}


def f1(pred: set[str], gold: set[str]) -> float:
    """Set-overlap F1 of pred against gold (0.0 when they share nothing)."""
    tp = len(pred & gold)
    if not tp:
        return 0.0
    p, r = tp / len(pred), tp / len(gold)
    return 2 * p * r / (p + r)


def best_column(result: dict, gold: set[str]) -> tuple[float, set[str]]:
    """The result column that best matches the gold answer, with its F1."""
    if result.get("status") != "ok" or not result.get("rows"):
        return 0.0, set()
    best = (0.0, set())
    for c in range(len(result["columns"])):
        values = answer_set([row[c] for row in result["rows"]], result.get("labels"))
        score = f1(values, gold)
        if score > best[0] or not best[1]:
            best = (score, values)
    return best


def summarise(records: list[dict]) -> dict:
    """Accuracy, mean F1 and accuracy per question kind for a list of scored records."""
    out = {"questions": len(records)}
    out["accuracy"] = round(sum(r["exact"] for r in records) / len(records), 3)
    out["F1"] = round(sum(r["f1"] for r in records) / len(records), 3)
    by_kind = defaultdict(list)
    for r in records:
        by_kind[r["kind"]].append(r["exact"])
    out["accuracy_by_kind"] = {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_kind.items())}
    return out


def main() -> None:
    """Score NL-to-SPARQL variants and plain RAG on a split; write the results to data/build/qa_*.json."""
    from .extraction import Ollama
    from .nl2sparql import NL2SPARQL, EntityIndex, SafeExecutor, schema_summary, with_prefixes
    from .pipeline import open_store
    from .rag_baseline import RAG

    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--final", action="store_true", help="only the chosen variant and the RAG baseline")
    ap.add_argument("--model", default="qwen2.5:7b")
    args = ap.parse_args()

    questions = load_questions(args.split)
    store, _ = open_store()
    llm = Ollama(args.model)
    executor = SafeExecutor()
    system = NL2SPARQL(llm, executor, EntityIndex(store), schema_summary())
    rag = RAG(store, llm)

    gold = {}
    for q in questions:
        res = executor.run(with_prefixes(q["sparql"]))
        assert res["status"] == "ok" and res["rows"], f"gold query {q['id']} returned nothing"
        gold[q["id"]] = answer_set(
            [row[res["columns"].index("answer")] for row in res["rows"]], res["labels"]
        )

    variants = {
        "sparql: schema only": dict(use_entities=False, repair=False),
        "sparql: + entity lookup": dict(use_entities=True, repair=False),
        "sparql: + entity lookup + repair": dict(use_entities=True, repair=True),
    }
    if args.final:
        variants = {"sparql: + entity lookup + repair": variants["sparql: + entity lookup + repair"]}

    results: dict = {"split": args.split, "model": args.model, "methods": {}}
    details: dict = {}
    for name, opts in variants.items():
        records, start = [], time.perf_counter()
        for q in questions:
            ans = system.ask(q["question"], **opts)
            score, values = best_column(ans.result, gold[q["id"]])
            records.append(
                {
                    "id": q["id"],
                    "kind": q["kind"],
                    "exact": values == gold[q["id"]],
                    "f1": score,
                    "query": ans.query,
                    "status": ans.result.get("status"),
                    "error": ans.result.get("error"),
                    "repaired": ans.repaired,
                }
            )
        results["methods"][name] = dict(summarise(records), seconds=round(time.perf_counter() - start, 1))
        details[name] = records
        print(name, results["methods"][name], flush=True)

    records, start = [], time.perf_counter()
    for q in questions:
        values = answer_set(rag.ask(q["question"]))
        records.append(
            {
                "id": q["id"],
                "kind": q["kind"],
                "exact": values == gold[q["id"]],
                "f1": f1(values, gold[q["id"]]),
                "answer": sorted(values),
            }
        )
    results["methods"]["plain RAG"] = dict(summarise(records), seconds=round(time.perf_counter() - start, 1))
    details["plain RAG"] = records
    print("plain RAG", results["methods"]["plain RAG"], flush=True)
    results["llm_calls_made"] = llm.calls
    executor.close()

    suffix = f"{args.split}{'_final' if args.final else ''}"
    (BUILD / f"qa_{suffix}.json").write_text(json.dumps(results, indent=2))
    (BUILD / f"qa_{suffix}_details.json").write_text(json.dumps(details, indent=2))
    print(f"-> {BUILD / f'qa_{suffix}.json'}")


if __name__ == "__main__":
    main()
