"""The ontology as a product: competency questions answered, every term documented, nothing undeclared."""

from pathlib import Path

import pytest
import yaml
from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.namespace import SKOS

from skillgraph import gaps, reason
from skillgraph.config import ONTOLOGY, REAL_ONTOLOGY, REAL_SHAPES, ROOT

FIXTURE = Path(__file__).parent / "fixtures" / "mini_real.ttl"
EX = "http://example.org/test/"
SG = "https://rithika-sr.github.io/skillgraph/ontology#"
CQS = yaml.safe_load((ROOT / "ontology" / "competency_questions.yaml").read_text())
PREFIXES = (
    gaps.PREFIXES
    + f"PREFIX ex: <{EX}>\n"
    + "PREFIX dcterms: <http://purl.org/dc/terms/>\nPREFIX dcat: <http://www.w3.org/ns/dcat#>\n"
    + "PREFIX void: <http://rdfs.org/ns/void#>\n"
)


@pytest.fixture(scope="module")
def store():
    s = reason.load([ONTOLOGY, REAL_ONTOLOGY, FIXTURE])
    reason.materialise(s)
    return s


def _short(term) -> object:
    v = term.value
    for ns in (EX, SG):
        if v.startswith(ns):
            return v[len(ns) :]
    try:
        return float(v) if "." in v else v
    except ValueError:
        return v


@pytest.mark.parametrize("cq", CQS, ids=[c["id"] for c in CQS])
def test_competency_question(store, cq):
    rows = [_short(r["answer"]) for r in store.query(PREFIXES + cq["sparql"])]
    expected = [float(x) if isinstance(x, float) else x for x in cq["expect"]]
    if cq.get("ordered"):
        assert rows == expected, cq["question"]
    else:
        assert sorted(map(str, rows)) == sorted(map(str, expected)), cq["question"]


def test_competency_questions_are_well_formed():
    ids = [c["id"] for c in CQS]
    assert len(ids) == len(set(ids))
    for c in CQS:
        assert c["question"].endswith("?") and c["expect"] and c["needs"]


# ---------------------------------------------------------------- ontology lint

ONT = Graph().parse(ONTOLOGY).parse(REAL_ONTOLOGY)
TERM_TYPES = (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty)
DECLARED = {s for t in TERM_TYPES for s in ONT.subjects(RDF.type, t)}
OWN_TERMS = sorted(t for t in DECLARED if isinstance(t, URIRef) and str(t).startswith(SG))
INDIVIDUALS = {s for s in ONT.subjects(RDF.type, None) if str(s).startswith(SG)} - DECLARED


@pytest.mark.parametrize("term", OWN_TERMS, ids=[str(t)[len(SG) :] for t in OWN_TERMS])
def test_every_term_has_label_and_comment(term):
    assert (term, RDFS.label, None) in ONT, "no rdfs:label"
    assert (term, RDFS.comment, None) in ONT or (term, SKOS.definition, None) in ONT, "no comment"


def test_every_individual_in_the_ontology_has_label_and_definition():
    for ind in INDIVIDUALS:
        if (ind, RDF.type, SKOS.ConceptScheme) in ONT:
            continue
        assert (ind, RDFS.label, None) in ONT and (ind, SKOS.definition, None) in ONT, ind


def _used_sg_terms(g: Graph) -> set:
    used = set(g.predicates()) | set(g.objects(None, RDF.type))
    return {t for t in used if isinstance(t, URIRef) and str(t).startswith(SG)}


@pytest.mark.parametrize(
    "path",
    [
        ROOT / "data" / "skillgraph.ttl",
        ROOT / "data" / "skillgraph_extended.ttl",
        *sorted((ROOT / "data" / "profiles").glob("*.ttl")),
        FIXTURE,
    ],
    ids=lambda p: p.name,
)
def test_data_uses_only_declared_terms(path):
    """A typo like sg:hasSkil would otherwise be a new, silent property."""
    undeclared = _used_sg_terms(Graph().parse(path)) - DECLARED
    assert not undeclared, sorted(undeclared)


def test_shapes_mention_only_declared_terms():
    shapes = Graph().parse(REAL_SHAPES)
    used = {t for t in shapes.all_nodes() if isinstance(t, URIRef) and str(t).startswith(SG)}
    shape_names = set(shapes.subjects(RDF.type, URIRef("http://www.w3.org/ns/shacl#NodeShape")))
    undeclared = used - DECLARED - shape_names - INDIVIDUALS
    assert not undeclared, sorted(undeclared)


def test_no_axioms_on_terms_we_do_not_own():
    """Adding a domain, range or superclass to someone else's term changes it for every importer."""
    axioms = (RDFS.domain, RDFS.range, RDFS.subClassOf, RDFS.subPropertyOf, OWL.equivalentClass)
    hijacked = [
        (s, p)
        for p in axioms
        for s in ONT.subjects(p, None)
        if isinstance(s, URIRef) and not str(s).startswith(SG)
    ]
    assert not hijacked, hijacked


def test_ontologies_carry_version_metadata():
    for o in ONT.subjects(RDF.type, OWL.Ontology):
        assert (o, OWL.versionIRI, None) in ONT and (o, OWL.versionInfo, None) in ONT, o


def test_published_copies_match_the_sources():
    """docs/ontology/ is what the namespace serves: run `make ontology-docs` after editing the ontology."""
    from skillgraph import ontodoc

    for name, src in ontodoc.FILES.items():
        assert (ontodoc.OUT / name).read_bytes() == src.read_bytes(), name
