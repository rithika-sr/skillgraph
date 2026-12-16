"""Skill-gap questions on the real graph, answered with SPARQL.

    python -m skillgraph.gaps --person sample-analyst --occupation "data scientist"
    python -m skillgraph.gaps --person sample-analyst --nearest
    python -m skillgraph.gaps --transferable

A required skill counts as covered in one of two ways:
  held          the person has exactly that skill
  via narrower  the person has a more specific skill under it in ESCO's
                hierarchy (SPARQL covers "query languages", because
                SPARQL sg:broaderSkill "query languages"). This relies on
                the reasoner: sg:broaderSkill is transitive, so chains of any
                length count.
Everything else is a gap: "not shown in the profile", the closed-world
reading from Phase 3. Held skills show the person's proficiency level
(Phase 11), so "held at Novice" reads differently from "held at Expert".
"""

from __future__ import annotations

import argparse

from pyoxigraph import Literal, Store

PREFIXES = """
PREFIX sg:   <https://rithika-sr.github.io/skillgraph/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
"""
PERSON = "https://rithika-sr.github.io/skillgraph/id/person/"


def _value(term):
    if term is None:
        return None
    if isinstance(term, Literal):
        v = term.value
        dt = term.datatype.value if term.datatype else ""
        if dt.endswith(("#decimal", "#integer", "#double")):
            return float(v)
        if dt.endswith("#boolean"):
            return v == "true"
        return v
    return term.value


def select(store: Store, query: str) -> list[dict]:
    """Run a SELECT and return plain dicts of Python values."""
    result = store.query(PREFIXES + query)
    names = [v.value for v in result.variables]
    return [{n: _value(sol[n]) for n in names} for sol in result]


def find_occupation(store: Store, label: str) -> str:
    """IRI of the ESCO occupation with this label (case-insensitive); exits if there is none."""
    rows = select(
        store,
        f"""SELECT ?o WHERE {{ ?o a sg:EscoOccupation ; rdfs:label ?l .
                FILTER(LCASE(STR(?l)) = LCASE({_lit(label)})) }}""",
    )
    if not rows:
        raise SystemExit(f"no ESCO occupation labelled {label!r} in the graph")
    return rows[0]["o"]


def _lit(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def gap(store: Store, person: str, occupation: str) -> list[dict]:
    """Every essential and optional skill of the occupation, with how the person covers it."""
    return select(
        store,
        f"""
        SELECT ?skill ?label ?kind (SAMPLE(?held) AS ?direct) (SAMPLE(?level) AS ?proficiency)
               (GROUP_CONCAT(DISTINCT ?viaLabel; separator=", ") AS ?via)
        WHERE {{
          {{ <{occupation}> sg:requiresSkill ?skill BIND("essential" AS ?kind) }}
          UNION
          {{ <{occupation}> sg:optionalSkill ?skill BIND("optional" AS ?kind)
             FILTER NOT EXISTS {{ <{occupation}> sg:requiresSkill ?skill }} }}
          ?skill rdfs:label ?label .
          OPTIONAL {{ <{person}> sg:hasSkill ?skill BIND(true AS ?held) }}
          OPTIONAL {{ <{person}> sg:hasSkillAssertion ?a . ?a sg:assertedSkill ?skill ;
                                 sg:proficiency/rdfs:label ?level }}
          OPTIONAL {{ <{person}> sg:hasSkill ?narrower .
                     ?narrower sg:broaderSkill ?skill ; rdfs:label ?viaLabel }}
        }}
        GROUP BY ?skill ?label ?kind
        ORDER BY ?kind ?label
        """,
    )


def status(row: dict) -> str:
    """How a gap row is covered: "held", "via narrower" or "missing"."""
    if row["direct"]:
        return "held"
    if row["via"]:
        return "via narrower"
    return "missing"


def nearest(store: Store, person: str, limit: int = 10) -> list[dict]:
    """ESCO occupations ranked by the share of their essential skills the person covers."""
    return select(
        store,
        f"""
        SELECT ?occupation ?label (COUNT(DISTINCT ?skill) AS ?essential)
               (COUNT(DISTINCT ?covered) AS ?covered_n)
        WHERE {{
          ?occupation a sg:EscoOccupation ; rdfs:label ?label ; sg:requiresSkill ?skill .
          OPTIONAL {{
            {{ <{person}> sg:hasSkill ?skill }} UNION {{ <{person}> sg:hasSkill/sg:broaderSkill ?skill }}
            BIND(?skill AS ?covered)
          }}
        }}
        GROUP BY ?occupation ?label
        ORDER BY DESC(?covered_n / ?essential) DESC(?covered_n) ?label
        LIMIT {int(limit)}
        """,
    )


def transferable(store: Store, limit: int = 15) -> list[dict]:
    """Skills essential to the most ESCO occupations in the slice."""
    return select(
        store,
        f"""
        SELECT ?skill ?label (COUNT(DISTINCT ?o) AS ?occupations)
        WHERE {{ ?o a sg:EscoOccupation ; sg:requiresSkill ?skill . ?skill rdfs:label ?label }}
        GROUP BY ?skill ?label
        ORDER BY DESC(?occupations) ?label
        LIMIT {int(limit)}
        """,
    )


def onet_view(store: Store, occupation: str, limit: int = 10) -> dict:
    """What O*NET adds for an ESCO occupation, through the crosswalk.

    Uses the exact matches if there are any, otherwise the close matches:
    averaging an exact match with looser ones would blur its ratings.
    """
    matches = select(
        store,
        f"""
        SELECT ?onet ?label ?code ?match WHERE {{
          VALUES ?match {{ skos:exactMatch skos:closeMatch }}
          <{occupation}> ?match ?onet . ?onet rdfs:label ?label ; sg:code ?code .
        }} ORDER BY ?match ?code
        """,
    )
    exact = [m for m in matches if m["match"].endswith("exactMatch")]
    matches = exact or matches
    if not matches:
        return {"matches": [], "skills": [], "software": []}
    values = " ".join(f"<{m['onet']}>" for m in matches)
    skills = select(
        store,
        f"""
        SELECT ?label (AVG(?imp) AS ?importance) (AVG(?lvl) AS ?level) WHERE {{
          VALUES ?onet {{ {values} }}
          ?r sg:ratedFor ?onet ; sg:ratedSkill ?s ; sg:importance ?imp .
          OPTIONAL {{ ?r sg:level ?lvl }}
          ?s rdfs:label ?label .
        }} GROUP BY ?label ORDER BY DESC(?importance) ?label LIMIT {int(limit)}
        """,
    )
    software = select(
        store,
        f"""
        SELECT ?sw ?label (COUNT(DISTINCT ?onet) AS ?occupations) WHERE {{
          VALUES ?onet {{ {values} }}
          ?onet sg:inDemandSoftware ?sw . ?sw rdfs:label ?label .
        }} GROUP BY ?sw ?label ORDER BY DESC(?occupations) ?label
        """,
    )
    return {"matches": matches, "skills": skills, "software": software}


def software_gap(store: Store, person: str, software: list[dict]) -> list[dict]:
    """The O*NET software rows, each marked with whether the person has that software as a skill."""
    held = {
        r["sw"]
        for r in select(store, f"SELECT ?sw WHERE {{ <{person}> sg:hasSkill ?sw . ?sw a sg:Software }}")
    }
    return [dict(s, held=s["sw"] in held) for s in software]


# ---------------------------------------------------------------- CLI


def _print_gap(rows: list[dict]) -> None:
    for kind in ("essential", "optional"):
        part = [r for r in rows if r["kind"] == kind]
        counts = {k: sum(status(r) == k for r in part) for k in ("held", "via narrower", "missing")}
        print(f"\n{kind.title()} skills ({len(part)}): " + ", ".join(f"{v} {k}" for k, v in counts.items()))
        for r in part:
            if kind == "optional" and status(r) == "missing":
                continue
            via = f"  (via {r['via']})" if status(r) == "via narrower" else ""
            level = f"  [{r['proficiency']}]" if r.get("proficiency") else ""
            print(f"  {status(r):13} {r['label']}{via}{level}")
        if kind == "essential":
            continue
        print(f"  ... and {counts['missing']} optional skills not shown in the profile")


def main() -> None:
    """Print a person's skill gap for an occupation, nearest occupations, or transferable skills."""
    from .pipeline import open_store

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--person", default="sample-analyst")
    ap.add_argument("--occupation")
    ap.add_argument("--nearest", action="store_true")
    ap.add_argument("--transferable", action="store_true")
    args = ap.parse_args()

    store, _ = open_store()
    person = PERSON + args.person

    if args.occupation:
        occ = find_occupation(store, args.occupation)
        rows = gap(store, person, occ)
        print(f"{args.person} -> {args.occupation} ({occ})")
        _print_gap(rows)
        view = onet_view(store, occ)
        if view["matches"]:
            names = ", ".join(
                f"{m['label']} ({m['code']}, {m['match'].rsplit('#', 1)[-1]})" for m in view["matches"]
            )
            print(f"\nO*NET, through the crosswalk: {names}")
            print("  Most important O*NET skills (importance 1-5, level 0-7):")
            for s in view["skills"]:
                level = f"{s['level']:.2f}" if s["level"] is not None else "  -  "
                print(f"    {s['importance']:.2f}  L{level}  {s['label']}")
            sw = software_gap(store, person, view["software"])
            print(f"  In-demand software ({len(sw)}), held / missing:")
            for s in sw:
                print(f"    {'held   ' if s['held'] else 'missing'}  {s['label']}")
    if args.nearest:
        print(f"Closest ESCO occupations for {args.person} (share of essential skills covered):")
        for r in nearest(store, person):
            share = r["covered_n"] / r["essential"]
            print(f"  {share:5.0%}  {int(r['covered_n']):2}/{int(r['essential']):<2}  {r['label']}")
    if args.transferable:
        print("Skills essential to the most occupations in the ESCO slice:")
        for r in transferable(store):
            print(f"  {int(r['occupations']):3}  {r['label']}")


if __name__ == "__main__":
    main()
