"""Compare the SPARQL rules in reason.py with owlrl: same facts? how fast?

    python -m skillgraph.benchmark            # hand-written graph (seconds)
    python -m skillgraph.benchmark --real     # + the real graph (owlrl takes minutes)

"Facts" are what the project uses: the classes of each individual and the
SkillGraph object-property links between individuals. owlrl also derives
OWL bookkeeping (owl:sameAs x x, owl:Thing types, property axioms), which
nothing here queries, so it is left out of the comparison.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import owlrl
from pyoxigraph import NamedNode
from rdflib import OWL, RDF, Graph, URIRef

from . import reason
from .config import BUILD, ONTOLOGY, REAL_ONTOLOGY, ROOT

SG = "https://rithika-sr.github.io/skillgraph/ontology#"
CURATED = [ONTOLOGY, ROOT / "data" / "skillgraph.ttl", ROOT / "data" / "skillgraph_extended.ttl"]
REAL = [REAL_ONTOLOGY, BUILD / "real.nt"]


def schema_terms(g: Graph) -> tuple[set, set]:
    """The IRIs declared in g as OWL classes, and as object, datatype or annotation properties."""
    classes = set(g.subjects(RDF.type, OWL.Class))
    props = {
        p
        for t in (OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty)
        for p in g.subjects(RDF.type, t)
    }
    return classes, props


def facts(triples, classes: set, props: set) -> set[tuple[str, str, str]]:
    """Reduce triples to the facts both reasoners are compared on.

    Keeps SkillGraph class memberships and SkillGraph property links between
    IRIs, skipping triples whose subject is itself a class or property.
    Returns them as (subject, predicate, object) string tuples.
    """
    out = set()
    for s, p, o in triples:
        if not isinstance(s, URIRef) or s in classes or s in props:
            continue
        if p == RDF.type and isinstance(o, URIRef) and str(o).startswith(SG):
            out.add((str(s), str(p), str(o)))
        elif str(p).startswith(SG) and p in props and isinstance(o, URIRef):
            out.add((str(s), str(p), str(o)))
    return out


def store_triples(store):
    """Yield the quads of an Oxigraph store as rdflib terms; non-IRI subjects and objects become None."""
    for q in store:
        o = q.object
        yield (
            URIRef(q.subject.value) if isinstance(q.subject, NamedNode) else None,
            URIRef(q.predicate.value),
            URIRef(o.value) if isinstance(o, NamedNode) else None,
        )


def compare(files: list[Path]) -> dict:
    """Reason over files with owlrl and with the SPARQL rules, and compare the facts.

    Returns triple counts and timings for both, the facts only one side derived
    (first 20 each), whether the fact sets are identical, and the process's peak memory.
    """
    g = Graph()
    for f in files:
        g.parse(f, format="nt" if f.suffix == ".nt" else "turtle")
    written = len(g)
    classes, props = schema_terms(g)

    start = time.perf_counter()
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    owlrl_secs = time.perf_counter() - start
    a = facts(g, classes, props)

    store = reason.load(files)
    info = reason.materialise(store)
    b = facts(store_triples(store), classes, props)
    return {
        "written_triples": written,
        "owlrl": {"seconds": round(owlrl_secs, 2), "triples_after": len(g)},
        "sparql_rules": {"seconds": info["seconds"], "triples_after": info["triples_after"]},
        "facts_compared": len(a | b),
        "only_owlrl": sorted(a - b)[:20],
        "only_rules": sorted(b - a)[:20],
        "identical": a == b,
        # ru_maxrss is in bytes on macOS and in kilobytes on Linux.
        "peak_memory_mb": round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1e6 if sys.platform == "darwin" else 1e3)
        ),
    }


def main() -> None:
    """Run the comparison (plus the real graph with --real); write data/build/benchmark.json and print it."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="also compare on the real graph")
    args = ap.parse_args()
    results = {"hand_written": compare(CURATED)}
    if args.real:
        results["real"] = compare(CURATED + REAL)
    BUILD.mkdir(parents=True, exist_ok=True)
    (BUILD / "benchmark.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
