"""Turn the raw ESCO slice, O*NET files and crosswalk into RDF.

    python -m skillgraph.to_rdf

Writes data/build/real.nt (N-Triples). Each function takes already-parsed
records, so the tests can feed it small fixtures.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef
from rdflib.namespace import SKOS

from .config import BUILD, ONET_VERSION, RAW

SG = Namespace("https://rithika-sr.github.io/skillgraph/ontology#")
SGR = Namespace("https://rithika-sr.github.io/skillgraph/id/")  # identifiers this project mints
ONET_OCC = "https://www.onetonline.org/link/summary/"
ONET_ELEMENT = "https://www.onetonline.org/find/descriptor/result/"

ESCO_TYPE = {"knowledge": SG.Knowledge, "skill": SG.Competence}
CROSSWALK_MATCH = {
    "exactMatch": SKOS.exactMatch,
    "closeMatch": SKOS.closeMatch,
    "broadMatch": SKOS.broadMatch,  # the O*NET occupation is broader than the ESCO one
    "narrowMatch": SKOS.narrowMatch,  # the O*NET occupation is narrower than the ESCO one
}


def slug(text: str) -> str:
    """URL-safe name. '+' and '#' are spelled out so C, C++ and C# stay distinct."""
    text = text.lower().replace("++", "pp").replace("+", "plus").replace("#", "sharp")
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def onet_occupation(code: str) -> URIRef:
    return URIRef(ONET_OCC + code)


def onet_element(element_id: str) -> URIRef:
    return URIRef(ONET_ELEMENT + element_id)


def _label(g: Graph, node, text: str) -> None:
    if text:
        g.add((node, RDFS.label, Literal(text, datatype=XSD.string)))


# ---------------------------------------------------------------- ESCO


def add_esco(g: Graph, data: dict) -> None:
    for uri, grp in data["isco_groups"].items():
        node = URIRef(uri)
        g.add((node, RDF.type, SG.IscoGroup))
        _label(g, node, grp["label"])
        if grp["code"]:
            g.add((node, SG.code, Literal(grp["code"])))
        for b in grp["broader"]:
            if b in data["isco_groups"]:
                g.add((node, SG.broaderGroup, URIRef(b)))

    skills = data["skills"]
    for uri, occ in data["occupations"].items():
        node = URIRef(uri)
        g.add((node, RDF.type, SG.EscoOccupation))
        _label(g, node, occ["label"])
        if occ["code"]:
            g.add((node, SG.code, Literal(occ["code"])))
        if occ["description"]:
            g.add((node, SKOS.definition, Literal(occ["description"])))
        for alt in occ["alt_labels"]:
            g.add((node, SKOS.altLabel, Literal(alt)))
        for grp in occ["isco_group"]:
            if grp in data["isco_groups"]:
                g.add((node, SG.iscoGroup, URIRef(grp)))
        for b in occ["broader_occupation"]:
            if b in data["occupations"]:
                g.add((node, SG.broaderOccupation, URIRef(b)))
        for s in occ["essential"]:
            if s in skills:
                g.add((node, SG.requiresSkill, URIRef(s)))
        for s in occ["optional"]:
            if s in skills:
                g.add((node, SG.optionalSkill, URIRef(s)))

    for uri, sk in skills.items():
        node = URIRef(uri)
        g.add((node, RDF.type, ESCO_TYPE.get(sk["type"], SG.Skill)))
        _label(g, node, sk["label"])
        if sk["description"]:
            g.add((node, SKOS.definition, Literal(sk["description"])))
        for alt in sk["alt_labels"]:
            g.add((node, SKOS.altLabel, Literal(alt)))
        if sk["reuse_level"]:
            g.add((node, SG.reuseLevel, Literal(sk["reuse_level"])))
        for b in sk["broader"]:
            if b in skills:
                g.add((node, SG.broaderSkill, URIRef(b)))
        for grp in sk["groups"]:
            gnode = URIRef(grp["uri"])
            if grp["uri"] in skills:  # a skill can sit under another skill: that's broaderSkill, not a group
                continue
            g.add((node, SG.inGroup, gnode))
            g.add((gnode, RDF.type, SG.SkillGroup))
            _label(g, gnode, grp["label"])


# ---------------------------------------------------------------- O*NET


def read_tsv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def add_onet_occupations(g: Graph, rows: list[dict]) -> None:
    for r in rows:
        node = onet_occupation(r["O*NET-SOC Code"])
        g.add((node, RDF.type, SG.OnetOccupation))
        _label(g, node, r["Title"])
        g.add((node, SG.code, Literal(r["O*NET-SOC Code"])))
        g.add((node, SKOS.definition, Literal(r["Description"])))


def add_onet_ratings(g: Graph, rows: list[dict], group_label: str) -> Counter:
    """Importance (IM) and level (LV) rows become one SkillRating node per occupation and skill.

    Rows O*NET recommends suppressing (too few or unreliable responses) are skipped.
    """
    stats: Counter = Counter()
    group = SGR["onet-skill-group/" + slug(group_label)]
    g.add((group, RDF.type, SG.SkillGroup))
    _label(g, group, group_label)
    for r in rows:
        if r["Recommend Suppress"] == "Y":
            stats["suppressed"] += 1
            continue
        scale = {"IM": SG.importance, "LV": SG.level}.get(r["Scale ID"])
        if scale is None:
            continue
        code, element = r["O*NET-SOC Code"], r["Element ID"]
        skill = onet_element(element)
        g.add((skill, RDF.type, SG.OnetSkill))
        _label(g, skill, r["Element Name"])
        g.add((skill, SG.code, Literal(element)))
        g.add((skill, SG.inGroup, group))
        rating = SGR[f"rating/{code}/{element}"]
        g.add((rating, RDF.type, SG.SkillRating))
        g.add((rating, SG.ratedFor, onet_occupation(code)))
        g.add((rating, SG.ratedSkill, skill))
        g.add((rating, scale, Literal(r["Data Value"], datatype=XSD.decimal)))
        stats[r["Scale ID"]] += 1
    return stats


def add_onet_software(g: Graph, rows: list[dict]) -> Counter:
    stats: Counter = Counter()
    names: dict[str, str] = {}
    for r in rows:
        occ = onet_occupation(r["O*NET-SOC Code"])
        key = slug(r["Workplace Example"])
        if names.setdefault(key, r["Workplace Example"]) != r["Workplace Example"]:
            raise ValueError(
                f"two software names share an identifier: {names[key]!r}, {r['Workplace Example']!r}"
            )
        sw = SGR["software/" + key]
        cat = SGR["software-category/" + r["Element ID"]]
        g.add((sw, RDF.type, SG.Software))
        _label(g, sw, r["Workplace Example"])
        g.add((sw, SG.hotTechnology, Literal(r["Hot Technology"] == "Y")))
        g.add((sw, SG.inGroup, cat))
        g.add((cat, RDF.type, SG.SkillGroup))
        _label(g, cat, r["Element Name"])
        g.add((cat, SG.code, Literal(r["Element ID"])))
        prop = SG.inDemandSoftware if r["In Demand"] == "Y" else SG.usesSoftware
        g.add((occ, prop, sw))
        stats["in_demand" if r["In Demand"] == "Y" else "uses"] += 1
    return stats


# ---------------------------------------------------------------- crosswalk


def read_crosswalk(path: Path) -> list[dict]:
    """The CSV starts with a metadata block; the table begins at the 'O*NET Id' header."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    start = next(i for i, r in enumerate(rows) if r and r[0] == "O*NET Id")
    header = rows[start]
    return [dict(zip(header, r)) for r in rows[start + 1 :] if r and r[0]]


def add_crosswalk(g: Graph, rows: list[dict], esco_occupations: set[str]) -> Counter:
    """Link ESCO occupations in the slice to O*NET occupations.

    Only ESCO *occupation* rows are used ('exactISCO' rows point at ISCO groups).
    """
    stats: Counter = Counter()
    for r in rows:
        prop = CROSSWALK_MATCH.get(r["Type of Match"])
        uri = r["ESCO or ISCO URI"]
        if prop is None or uri not in esco_occupations:
            continue
        g.add((URIRef(uri), prop, onet_occupation(r["O*NET Id"])))
        stats[r["Type of Match"]] += 1
    return stats


# ---------------------------------------------------------------- main


def build(raw: Path = RAW) -> tuple[Graph, dict]:
    g = Graph()
    g.bind("sg", SG)
    g.bind("sgr", SGR)
    esco = json.loads((raw / "esco" / "esco_slice.json").read_text())
    add_esco(g, esco)

    onet_dir = raw / "onet" / ONET_VERSION
    add_onet_occupations(g, read_tsv(onet_dir / "Occupation Data.txt"))
    basic = add_onet_ratings(g, read_tsv(onet_dir / "Essential Skills.txt"), "O*NET essential skills")
    cross = add_onet_ratings(g, read_tsv(onet_dir / "Transferable Skills.txt"), "O*NET transferable skills")
    software = add_onet_software(g, read_tsv(onet_dir / "Software Skills.txt"))
    xwalk = add_crosswalk(
        g, read_crosswalk(raw / "crosswalk" / "esco_onet_crosswalk.csv"), set(esco["occupations"])
    )
    stats = {
        "esco_retrieved": esco["retrieved"],
        "triples": len(g),
        "esco_occupations": len(esco["occupations"]),
        "esco_skills": len(esco["skills"]),
        "onet_ratings": {"essential": dict(basic), "transferable": dict(cross)},
        "onet_software_links": dict(software),
        "crosswalk_links": dict(xwalk),
    }
    return g, stats


def main() -> None:
    g, stats = build()
    BUILD.mkdir(parents=True, exist_ok=True)
    g.serialize(BUILD / "real.nt", format="nt", encoding="utf-8")
    (BUILD / "real_stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
