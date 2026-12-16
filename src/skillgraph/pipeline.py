"""Build the real-data graph and refuse to continue if it's wrong.

    python -m skillgraph.pipeline

1. Convert the raw downloads to RDF          (to_rdf)
2. Validate what was written with SHACL       gate: must conform
3. Load everything into Oxigraph and reason   (reason)
4. Check consistency                           gate: no individual in two disjoint classes

Writes data/build/real.nt and data/build/stats.json (counts and timings).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pyshacl
from pyoxigraph import Store
from rdflib import Graph

from . import reason, to_rdf
from .config import BUILD, ONTOLOGY, REAL_ONTOLOGY, REAL_SHAPES, ROOT

CURATED = [ROOT / "data" / "skillgraph.ttl", ROOT / "data" / "skillgraph_extended.ttl"]
PROFILES = sorted((ROOT / "data" / "profiles").glob("*.ttl"))


def fail(message: str) -> None:
    """Print a STOP message to stderr and exit with status 1."""
    print(f"STOP: {message}", file=sys.stderr)
    sys.exit(1)


def validate(g: Graph) -> tuple[bool, str, float]:
    """SHACL-validate g against the real-data shapes; return (conforms, report text, seconds)."""
    start = time.perf_counter()
    conforms, _, text = pyshacl.validate(
        g,
        shacl_graph=Graph().parse(REAL_SHAPES),
        ont_graph=Graph().parse(REAL_ONTOLOGY),
        inference="none",
        allow_warnings=True,
    )
    return conforms, text, time.perf_counter() - start


def open_store(nt: Path = BUILD / "real.nt", reasoned: bool = True) -> tuple[Store, dict]:
    """The whole graph in Oxigraph: ontologies, curated data, real data, sample profiles."""
    start = time.perf_counter()
    store = reason.load([ONTOLOGY, REAL_ONTOLOGY, *CURATED, nt, *PROFILES])
    info = {"load_seconds": round(time.perf_counter() - start, 2)}
    if reasoned:
        info.update(reason.materialise(store))
    return store, info


def main() -> None:
    """Convert, validate, reason and consistency-check the real graph; write real.nt and stats.json."""
    BUILD.mkdir(parents=True, exist_ok=True)
    stats: dict = {}

    start = time.perf_counter()
    g, stats["sources"] = to_rdf.build()
    g.serialize(BUILD / "real.nt", format="nt", encoding="utf-8")
    stats["convert_seconds"] = round(time.perf_counter() - start, 2)
    print(f"1. converted: {len(g):,} triples in {stats['convert_seconds']} s")

    conforms, report, secs = validate(g)
    stats["shacl_seconds"] = round(secs, 2)
    if not conforms:
        print(report[:4000], file=sys.stderr)
        fail("the real data does not conform to ontology/skillgraph_real.shapes.ttl")
    for profile in PROFILES:
        ok, text, _ = validate(Graph().parse(profile))
        if not ok:
            print(text[:4000], file=sys.stderr)
            fail(f"{profile.name} does not conform to ontology/skillgraph_real.shapes.ttl")
    print(f"2. SHACL: real data and {len(PROFILES)} profile(s) conform ({secs:.1f} s)")

    store, info = open_store()
    stats["reasoning"] = info
    print(
        f"3. reasoned: {info['triples_before']:,} -> {info['triples_after']:,} triples "
        f"(+{info['inferred']:,}) in {info['seconds']} s, {info['rounds']} rounds"
    )

    clashes = reason.contradictions(store)
    if clashes:
        for x, c1, c2 in clashes:
            print(f"   {x} is both {c1} and {c2}", file=sys.stderr)
        fail("the graph is inconsistent")
    print("4. consistent: no individual is in two disjoint classes")

    (BUILD / "stats.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
