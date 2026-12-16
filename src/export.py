"""Export the reasoned SkillGraph for the browser-based SkillGraph Explorer.

Writes three files to docs/data/:
  graph.json       nodes, edges and class metadata the Explorer draws
                   (each edge and type is flagged as written or inferred)
  skillgraph.ttl   the reasoned graph for the in-browser SPARQL console,
                   with OWL bookkeeping removed
  queries.json     the example queries from queries/*.rq

Before exporting it checks, and stops on failure:
  1. consistency: owlrl must report no contradictions (Phase 5)
  2. validity: the raw data must conform to the SHACL shapes (Phase 4)
  3. no prerequisite cycles (a skill that is, through a chain, its own prerequisite)

Run from the repository root:  python src/export.py
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

import owlrl
from pyshacl import validate
from rdflib import BNode, Graph, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import OWL, SKOS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data"
SG = Namespace("https://rithika-sr.github.io/skillgraph/ontology#")
OWLRL_ERROR = URIRef("http://www.daml.org/2002/03/agents/agent-ont#error")

DATA_FILES = [ROOT / "data" / "skillgraph.ttl", ROOT / "data" / "skillgraph_extended.ttl"]

# What the Explorer draws as edges. sg:requires is left out: it's the inverse
# of sg:prerequisiteOf, so it would draw every prerequisite link twice.
EDGE_PROPERTIES = [SG.hasSkill, SG.hasRole, SG.requiresSkill, SG.teaches, SG.prerequisiteOf]
KINDS = [SG.Person, SG.Role, SG.Course, SG.Skill]
# Top-level skill areas: the eight direct subclasses of sg:Skill, in the fixed
# order the Explorer's colour palette uses. A skill in two areas (SPARQL) is
# coloured by the first match in PRIMARY_AREA_PRIORITY.
AREAS = [SG.ProgrammingSkill, SG.QuerySkill, SG.SemanticWebSkill, SG.MachineLearningSkill,
         SG.DataEngineeringSkill, SG.CloudSkill, SG.VisualizationSkill, SG.MLOpsSkill]
PRIMARY_AREA_PRIORITY = [SG.SemanticWebSkill] + [a for a in AREAS if a != SG.SemanticWebSkill]

# Triples that only matter to the reasoner, not to people or SPARQL users.
BOOKKEEPING_OBJECTS = {OWL.Thing, OWL.Nothing, RDFS.Resource, OWL.NamedIndividual, RDFS.Class, RDF.Property}
BOOKKEEPING_PREDICATES = {OWL.sameAs, OWL.differentFrom}
REFLEXIVE_SCHEMA = {RDFS.subClassOf, RDFS.subPropertyOf, OWL.equivalentClass, OWL.equivalentProperty}


def short(term):
    return str(term).split("#")[-1]


def fail(message):
    sys.exit(f"export stopped: {message}")


def load():
    ontology = Graph().parse(ROOT / "ontology" / "skillgraph.owl.ttl")
    written = Graph()
    for path in DATA_FILES:
        written.parse(path)
    reasoned = Graph()
    reasoned += ontology
    reasoned += written
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(reasoned)
    return ontology, written, reasoned


def check(ontology, written, reasoned):
    errors = [str(e) for e in reasoned.objects(None, OWLRL_ERROR)]
    if errors:
        fail("the data is inconsistent:\n  " + "\n  ".join(errors))
    shapes = Graph().parse(ROOT / "ontology" / "skillgraph.shapes.ttl")
    conforms, _, text = validate(written, shacl_graph=shapes, ont_graph=ontology, inference="none")
    if not conforms:
        fail("SHACL validation failed:\n" + text)
    cycles = [short(s) for s, o in reasoned.subject_objects(SG.prerequisiteOf) if s == o]
    if cycles:
        fail("prerequisite cycle through " + ", ".join(sorted(cycles)))


def is_ours(term):
    return isinstance(term, URIRef) and str(term).startswith(str(SG))


def our_classes(ontology):
    return {c for c in ontology.subjects(RDF.type, OWL.Class) if is_ours(c)}


def class_info(ontology):
    info = []
    for cls in sorted(our_classes(ontology), key=short):
        parents = sorted(short(p) for p in ontology.objects(cls, RDFS.subClassOf) if is_ours(p))
        info.append({
            "id": short(cls),
            "label": str(ontology.value(cls, RDFS.label) or short(cls)),
            "comment": str(ontology.value(cls, RDFS.comment) or ""),
            "parents": parents,
            "defined": (cls, OWL.equivalentClass, None) in ontology,
        })
    return info


def build_json(ontology, written, reasoned):
    classes = our_classes(ontology)
    nodes, ids = [], set()
    for node in sorted({s for s in reasoned.subjects(RDF.type, None) if is_ours(s)}, key=short):
        types = set(reasoned.objects(node, RDF.type)) & classes
        kind = next((k for k in KINDS if k in types), None)
        if kind is None:
            continue  # a class or property, not an individual
        areas = [a for a in AREAS if a in types]
        primary = next((a for a in PRIMARY_AREA_PRIORITY if a in types), None)
        links = [{"iri": str(o), "match": "exact"} for o in reasoned.objects(node, SKOS.exactMatch)]
        links += [{"iri": str(o), "match": "close"} for o in reasoned.objects(node, SKOS.closeMatch)]
        nodes.append({
            "id": short(node),
            "iri": str(node),
            "label": str(reasoned.value(node, RDFS.label) or short(node)),
            "comment": str(reasoned.value(node, RDFS.comment) or ""),
            "kind": short(kind),
            "area": short(primary) if primary else None,
            "areas": [short(a) for a in areas],
            "types": sorted(({"id": short(t), "inferred": (node, RDF.type, t) not in written} for t in types),
                            key=lambda t: (t["inferred"], t["id"])),
            "esco": sorted(links, key=lambda l: l["match"]),
        })
        ids.add(node)

    edges = []
    for prop in EDGE_PROPERTIES:
        for s, o in sorted(reasoned.subject_objects(prop), key=lambda so: (short(so[0]), short(so[1]))):
            if s in ids and o in ids and s != o:
                edges.append({"source": short(s), "target": short(o), "property": short(prop),
                              "inferred": (s, prop, o) not in written})

    properties = [{"id": short(p), "label": str(ontology.value(p, RDFS.label)), "comment": str(ontology.value(p, RDFS.comment))}
                  for p in EDGE_PROPERTIES]
    inferred = sum(e["inferred"] for e in edges)
    counts = {kind: sum(n["kind"] == kind for n in nodes) for kind in ("Person", "Role", "Course", "Skill")}
    return {
        "meta": {
            "generated": date.today().isoformat(),
            "source": "https://github.com/rithika-sr/skillgraph",
            "nodes": len(nodes),
            "edges": len(edges),
            "inferredEdges": inferred,
            "inferredTypes": sum(t["inferred"] for n in nodes for t in n["types"]),
            "counts": counts,
            "writtenTriples": len(written),
            "reasonedTriples": len(reasoned),
        },
        "areas": [short(a) for a in AREAS],
        "classes": class_info(ontology),
        "properties": properties,
        "nodes": nodes,
        "edges": edges,
    }


def clean_turtle(reasoned):
    """The reasoned graph without blank nodes and OWL bookkeeping."""
    clean = Graph()
    for prefix, ns in (("sg", SG), ("rdf", RDF), ("rdfs", RDFS), ("owl", OWL), ("skos", SKOS),
                       ("esco", Namespace("http://data.europa.eu/esco/skill/"))):
        clean.bind(prefix, ns)
    for s, p, o in reasoned:
        if not is_ours(s) or isinstance(o, BNode):
            continue
        if p in BOOKKEEPING_PREDICATES or o in BOOKKEEPING_OBJECTS:
            continue
        if p in REFLEXIVE_SCHEMA and s == o:
            continue
        if p == RDF.type and isinstance(o, URIRef) and str(o).startswith("http://www.w3.org/2002/07/owl#") \
                and o not in (OWL.Class, OWL.ObjectProperty, OWL.TransitiveProperty):
            continue
        if isinstance(o, Literal) and p not in (RDFS.label, RDFS.comment):
            continue
        clean.add((s, p, o))
    return clean


def export_queries():
    queries = []
    for path in sorted((ROOT / "queries").glob("*.rq")):
        text = path.read_text()
        first = next(line for line in text.splitlines() if line.startswith("#"))
        title = re.sub(r"^#\s*Q\d+\s*[—-]\s*", "", first).strip()
        queries.append({"file": path.name, "title": title, "query": text})
    return queries


def main():
    ontology, written, reasoned = load()
    check(ontology, written, reasoned)
    OUT.mkdir(parents=True, exist_ok=True)

    graph = build_json(ontology, written, reasoned)
    (OUT / "graph.json").write_text(json.dumps(graph, indent=1, ensure_ascii=False), encoding="utf-8")

    clean = clean_turtle(reasoned)
    header = (f"# SkillGraph, reasoned with owlrl (OWL 2 RL) and exported {date.today().isoformat()}.\n"
              "# Generated by src/export.py from ontology/skillgraph.owl.ttl, data/skillgraph.ttl and\n"
              "# data/skillgraph_extended.ttl. Blank nodes and OWL bookkeeping are removed.\n\n")
    (OUT / "skillgraph.ttl").write_text(header + clean.serialize(format="turtle"), encoding="utf-8")

    queries = export_queries()
    (OUT / "queries.json").write_text(json.dumps(queries, indent=1, ensure_ascii=False), encoding="utf-8")

    m = graph["meta"]
    print(f"checks passed: consistent, SHACL conforms, no prerequisite cycles")
    print(f"graph.json:     {m['nodes']} nodes {m['counts']}, {m['edges']} edges ({m['inferredEdges']} inferred), "
          f"{m['inferredTypes']} inferred types")
    print(f"skillgraph.ttl: {len(clean)} triples (from {m['reasonedTriples']} after reasoning, {m['writtenTriples']} written)")
    print(f"queries.json:   {len(queries)} queries")


if __name__ == "__main__":
    main()
