"""Reasoning rules, consistency check, SHACL shapes and gap queries, on small graphs."""

from pathlib import Path

import pyshacl
import pytest
from rdflib import Graph

from skillgraph import benchmark, gaps, reason
from skillgraph.config import ONTOLOGY, REAL_ONTOLOGY, REAL_SHAPES, ROOT

FIXTURE = Path(__file__).parent / "fixtures" / "mini_real.ttl"
EX = "http://example.org/test/"


@pytest.fixture(scope="module")
def store():
    s = reason.load([ONTOLOGY, REAL_ONTOLOGY, FIXTURE])
    reason.materialise(s)
    return s


def test_rules_match_owlrl_on_hand_written_graph():
    result = benchmark.compare(benchmark.CURATED)
    assert result["identical"], (result["only_owlrl"], result["only_rules"])
    assert result["facts_compared"] > 500


def test_rules_match_owlrl_with_real_ontology():
    """Covers the real-data axioms too: sub-properties, the property chain, functional properties."""
    result = benchmark.compare([ONTOLOGY, REAL_ONTOLOGY, FIXTURE])
    assert result["identical"], (result["only_owlrl"], result["only_rules"])


def test_property_chain_derives_has_skill(store):
    assert ask(store, f"<{EX}pat> sg:hasSkill <{EX}statistics> , <{EX}sparqlDialect>")


def ask(store, pattern: str) -> bool:
    return bool(store.query(gaps.PREFIXES + f"ASK {{ {pattern} }}"))


def test_ask_helper_can_say_no(store):
    assert not ask(store, f"<{EX}queryLanguages> sg:broaderSkill <{EX}sparql>")


def test_transitive_broader_skill(store):
    assert ask(store, f"<{EX}sparqlDialect> sg:broaderSkill <{EX}queryLanguages>")


def test_subclass_and_subproperty_inference(store):
    assert ask(store, f"<{EX}analyst> a sg:Role . <{EX}sparql> a sg:Skill")
    assert ask(store, f"<{EX}onetAnalyst> sg:usesSoftware <{EX}toolA>")  # from sg:inDemandSoftware


def test_consistent_fixture_has_no_contradictions(store):
    assert reason.contradictions(store) == []


def test_course_used_as_skill_is_a_contradiction():
    broken = reason.load([ONTOLOGY, ROOT / "data" / "skillgraph.ttl", ROOT / "data" / "broken_examples.ttl"])
    reason.materialise(broken)
    clashes = reason.contradictions(broken)
    assert any(x.endswith("#IntroToSPARQL") for x, _, _ in clashes)


def test_gap_statuses(store):
    rows = {r["label"]: gaps.status(r) for r in gaps.gap(store, EX + "pat", EX + "analyst")}
    assert rows == {
        "statistics": "held",
        "query languages": "via narrower",  # two steps up from "a SPARQL dialect"
        "report results": "missing",
        "build dashboards": "missing",
    }


def test_nearest_ranks_by_share_covered(store):
    rows = gaps.nearest(store, EX + "pat")
    assert [r["label"] for r in rows] == ["test analyst", "test engineer"]
    assert (rows[0]["covered_n"], rows[0]["essential"]) == (2, 3)


def test_onet_view_prefers_exact_matches(store):
    view = gaps.onet_view(store, EX + "analyst")
    assert [m["label"] for m in view["matches"]] == ["Test Analysts"]
    assert view["skills"][0]["label"] == "Mathematics"
    assert [s["label"] for s in view["software"]] == ["Tool A"]
    assert gaps.software_gap(store, EX + "pat", view["software"])[0]["held"]


def _validate(extra: str = "") -> bool:
    g = Graph().parse(FIXTURE)
    g.parse(
        data="@prefix sg: <https://rithika-sr.github.io/skillgraph/ontology#> . @prefix ex: <http://example.org/test/> . "
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> . @prefix dcterms: <http://purl.org/dc/terms/> . "
        + extra,
        format="turtle",
    )
    conforms, _, _ = pyshacl.validate(
        g, shacl_graph=Graph().parse(REAL_SHAPES), ont_graph=Graph().parse(REAL_ONTOLOGY), inference="none"
    )
    return conforms


def test_shapes_accept_fixture():
    assert _validate()


@pytest.mark.parametrize(
    "bad",
    [
        'ex:r2 a sg:SkillRating ; sg:ratedFor ex:onetAnalyst ; sg:ratedSkill ex:math ; sg:importance "6"^^xsd:decimal ;'
        " dcterms:source ex:onetTest .",  # importance above 5
        "ex:queryLanguages sg:broaderSkill ex:sparqlDialect .",  # a cycle
        'ex:onetBad a sg:OnetOccupation ; rdfs:label "Bad" ; sg:code "1511" ; dcterms:source ex:onetTest .',
        'ex:orphan a sg:EscoOccupation ; sg:code "1" ; sg:requiresSkill ex:statistics ; dcterms:source ex:escoTest .',
        # Phase 11: provenance and proficiency
        'ex:unsourced a sg:Knowledge ; rdfs:label "no source" .',  # no dcterms:source
        'ex:twoSources a sg:Knowledge ; rdfs:label "x" ; dcterms:source ex:escoTest , ex:onetTest .',
        'ex:notADataset a sg:Knowledge ; rdfs:label "x" ; dcterms:source ex:statistics .',
        "ex:patX a sg:SkillAssertion ; sg:assertedSkill ex:reporting ; sg:proficiency sg:Guru ;"
        " dcterms:source ex:profiles .",  # not on the scale
        "ex:patY a sg:SkillAssertion ; sg:assertedSkill ex:reporting ; dcterms:source ex:profiles .",  # no level
        "ex:pat sg:hasSkillAssertion ex:patZ . ex:patZ a sg:SkillAssertion ; sg:assertedSkill ex:statistics ;"
        " sg:proficiency sg:Expert ; dcterms:source ex:profiles .",  # a second claim about statistics
    ],
)
def test_shapes_reject_bad_data(bad):
    assert not _validate("@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . " + bad)


def test_load_fills_an_empty_store_that_is_passed_in():
    from pyoxigraph import Store

    store = Store()
    returned = reason.load([ROOT / "ontology" / "skillgraph.owl.ttl"], store)
    assert returned is store and len(store) > 0
