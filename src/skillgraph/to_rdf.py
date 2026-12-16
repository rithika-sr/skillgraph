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
from rdflib.namespace import DCAT, DCTERMS, SKOS, VOID

from .config import BUILD, ONET_VERSION, RAW

SG = Namespace("https://rithika-sr.github.io/skillgraph/ontology#")
SGR = Namespace("https://rithika-sr.github.io/skillgraph/id/")  # identifiers this project mints
ONET_OCC = "https://www.onetonline.org/link/summary/"
ONET_ELEMENT = "https://www.onetonline.org/find/descriptor/result/"

# The sources, each described once as a dcat:Dataset (see add_sources).
ESCO_DS = SGR["dataset/esco-v1.1.0"]
ONET_DS = SGR["dataset/onet-31.1"]
CROSSWALK_DS = SGR["dataset/esco-onet-crosswalk-v1"]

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
    """IRI of an O*NET occupation from its O*NET-SOC code."""
    return URIRef(ONET_OCC + code)


def onet_element(element_id: str) -> URIRef:
    """IRI of an O*NET skill from its element ID."""
    return URIRef(ONET_ELEMENT + element_id)


def _new(g: Graph, node, cls, source) -> None:
    """Type a resource and record which dataset it comes from."""
    g.add((node, RDF.type, cls))
    g.add((node, DCTERMS.source, source))


def _label(g: Graph, node, text: str) -> None:
    if text:
        g.add((node, RDFS.label, Literal(text, datatype=XSD.string)))


# ---------------------------------------------------------------- ESCO


def add_esco(g: Graph, data: dict) -> None:
    """Add the ESCO slice to g: ISCO groups, occupations, skills and skill groups.

    Links to groups, occupations or skills outside the slice are left out.
    """
    for uri, grp in data["isco_groups"].items():
        node = URIRef(uri)
        _new(g, node, SG.IscoGroup, ESCO_DS)
        _label(g, node, grp["label"])
        if grp["code"]:
            g.add((node, SG.code, Literal(grp["code"])))
        for b in grp["broader"]:
            if b in data["isco_groups"]:
                g.add((node, SG.broaderGroup, URIRef(b)))

    skills = data["skills"]
    for uri, occ in data["occupations"].items():
        node = URIRef(uri)
        _new(g, node, SG.EscoOccupation, ESCO_DS)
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
        _new(g, node, ESCO_TYPE.get(sk["type"], SG.Skill), ESCO_DS)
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
            _new(g, gnode, SG.SkillGroup, ESCO_DS)
            _label(g, gnode, grp["label"])


# ---------------------------------------------------------------- O*NET


def read_tsv(path: Path) -> list[dict]:
    """Rows of a tab-separated O*NET file as dicts."""
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def add_onet_occupations(g: Graph, rows: list[dict]) -> None:
    """Add each O*NET occupation with its title, code and description."""
    for r in rows:
        node = onet_occupation(r["O*NET-SOC Code"])
        _new(g, node, SG.OnetOccupation, ONET_DS)
        _label(g, node, r["Title"])
        g.add((node, SG.code, Literal(r["O*NET-SOC Code"])))
        g.add((node, SKOS.definition, Literal(r["Description"])))


def add_onet_ratings(g: Graph, rows: list[dict], group_label: str) -> Counter:
    """Importance (IM) and level (LV) rows become one SkillRating node per occupation and skill.

    Rows O*NET recommends suppressing (too few or unreliable responses) are skipped.
    """
    stats: Counter = Counter()
    group = SGR["onet-skill-group/" + slug(group_label)]
    _new(g, group, SG.SkillGroup, ONET_DS)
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
        _new(g, skill, SG.OnetSkill, ONET_DS)
        _label(g, skill, r["Element Name"])
        g.add((skill, SG.code, Literal(element)))
        g.add((skill, SG.inGroup, group))
        rating = SGR[f"rating/{code}/{element}"]
        _new(g, rating, SG.SkillRating, ONET_DS)
        g.add((rating, SG.ratedFor, onet_occupation(code)))
        g.add((rating, SG.ratedSkill, skill))
        g.add((rating, scale, Literal(r["Data Value"], datatype=XSD.decimal)))
        stats[r["Scale ID"]] += 1
    return stats


def add_onet_software(g: Graph, rows: list[dict]) -> Counter:
    """Add O*NET software, its categories, and in-demand or used-by links from occupations.

    Raises ValueError if two different software names slugify to the same identifier.
    Returns counts of in-demand and plain usage links.
    """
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
        _new(g, sw, SG.Software, ONET_DS)
        _label(g, sw, r["Workplace Example"])
        g.add((sw, SG.hotTechnology, Literal(r["Hot Technology"] == "Y")))
        g.add((sw, SG.inGroup, cat))
        _new(g, cat, SG.SkillGroup, ONET_DS)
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


# ---------------------------------------------------------------- sources


def add_sources(g: Graph, crosswalk: Counter) -> None:
    """Describe each source once: what it is, who publishes it, which version, under what terms."""

    def dataset(node, title, publisher, version, page, licence=None):
        g.add((node, RDF.type, DCAT.Dataset))
        g.add((node, DCTERMS.title, Literal(title)))
        g.add((node, DCTERMS.publisher, Literal(publisher)))
        g.add((node, DCAT.version, Literal(version)))
        g.add((node, DCAT.landingPage, URIRef(page)))
        if licence:
            g.add((node, DCTERMS.license, URIRef(licence)))

    # ESCO's pages state no data licence (its API software is EUPL 1.2), so none is claimed here.
    dataset(ESCO_DS, "ESCO", "European Commission", "v1.1.0", "https://esco.ec.europa.eu/")
    dataset(
        ONET_DS,
        "O*NET 31.1 Database",
        "US Department of Labor, Employment and Training Administration",
        "31.1",
        "https://www.onetcenter.org/database.html",
        "https://creativecommons.org/licenses/by/4.0/",
    )
    dataset(
        CROSSWALK_DS,
        "ESCO - O*NET-SOC crosswalk",
        "European Commission and US Department of Labor",
        "v1 (ESCO v1.1.0)",
        "https://esco.ec.europa.eu/en/use-esco/other-crosswalks",
    )
    g.add((CROSSWALK_DS, RDF.type, VOID.Linkset))
    g.add((CROSSWALK_DS, VOID.subjectsTarget, ESCO_DS))
    g.add((CROSSWALK_DS, VOID.objectsTarget, ONET_DS))
    for match, n in sorted(crosswalk.items()):
        if n:
            g.add((CROSSWALK_DS, VOID.linkPredicate, CROSSWALK_MATCH[match]))
    g.add((CROSSWALK_DS, VOID.triples, Literal(sum(crosswalk.values()))))


# ---------------------------------------------------------------- main


def build(raw: Path = RAW) -> tuple[Graph, dict]:
    """Convert the raw ESCO slice, O*NET files and crosswalk to one graph; return it with counts."""
    g = Graph()
    g.bind("sg", SG)
    g.bind("sgr", SGR)
    g.bind("dcterms", DCTERMS)
    g.bind("dcat", DCAT)
    g.bind("void", VOID)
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
    add_sources(g, xwalk)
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
    """Convert the raw data and write data/build/real.nt and real_stats.json."""
    g, stats = build()
    BUILD.mkdir(parents=True, exist_ok=True)
    g.serialize(BUILD / "real.nt", format="nt", encoding="utf-8")
    (BUILD / "real_stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
