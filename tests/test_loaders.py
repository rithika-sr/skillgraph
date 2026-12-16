"""ESCO walk and RDF conversion, with fake API responses and tiny inputs (no network)."""

import pytest
from rdflib import Graph, URIRef

from skillgraph import esco, to_rdf

E = "http://data.europa.eu/esco/"


def link(uri, title="x", **extra):
    return dict(uri=uri, title=title, **extra)


# A fake ESCO API: one ISCO group, an occupation with a narrower occupation,
# skills with a broader chain, and one broader skill the API doesn't return.
RESOURCES = {
    E + "isco/C25": {
        "title": "ICT professionals",
        "code": "25",
        "_links": {"narrowerOccupation": [link(E + "occupation/a")]},
    },
    E + "occupation/a": {
        "title": "analyst",
        "code": "25.1",
        "_links": {
            "broaderIscoGroup": [link(E + "isco/C25")],
            "hasEssentialSkill": [link(E + "skill/sparql")],
            "hasOptionalSkill": [link(E + "skill/stats")],
            "narrowerOccupation": [link(E + "occupation/b")],
        },
    },
    E + "occupation/b": {
        "title": "junior analyst",
        "code": "25.1.1",
        "_links": {
            "broaderOccupation": [link(E + "occupation/a")],
            "hasEssentialSkill": [link(E + "skill/stats")],
        },
    },
    E + "skill/sparql": {
        "title": "SPARQL",
        "_links": {
            "hasSkillType": [link(E + "skill-type/knowledge")],
            "hasReuseLevel": [link(E + "skill-reuse-level/cross-sector")],
            "broaderSkill": [link(E + "skill/ql")],
            "broaderHierarchyConcept": [link(E + "isced-f/0613", "software")],
        },
    },
    E + "skill/ql": {
        "title": "query languages",
        "_links": {
            "hasSkillType": [link(E + "skill-type/knowledge")],
            "broaderSkill": [link(E + "skill/gone")],
        },
    },
    E + "skill/stats": {
        "title": "statistics",
        "_links": {"hasSkillType": [link(E + "skill-type/knowledge")]},
    },
}


class FakeFetch:
    def __init__(self):
        self.calls = []

    def __call__(self, path, params):
        self.calls.append((path, params))
        if "uri" in params:
            return RESOURCES[params["uri"]]
        return {"_embedded": {u: RESOURCES[u] for u in params["uris"] if u in RESOURCES}}


def test_build_slice_walks_down_and_up():
    fetch = FakeFetch()
    data = esco.build_slice(fetch, roots=("C25",))
    assert set(data["occupations"]) == {E + "occupation/a", E + "occupation/b"}
    assert set(data["skills"]) == {E + "skill/sparql", E + "skill/ql", E + "skill/stats"}
    assert data["skills"][E + "skill/sparql"]["type"] == "knowledge"
    assert data["skills"][E + "skill/sparql"]["reuse_level"] == "cross-sector"
    # "gone" is asked for once and not retried forever
    asked = [u for p, q in fetch.calls if "uris" in q for u in q["uris"]]
    assert asked.count(E + "skill/gone") == 1


def test_esco_to_rdf():
    data = esco.build_slice(FakeFetch(), roots=("C25",))
    g = Graph()
    to_rdf.add_esco(g, data)
    sg = to_rdf.SG
    a, b = URIRef(E + "occupation/a"), URIRef(E + "occupation/b")
    assert (a, sg.requiresSkill, URIRef(E + "skill/sparql")) in g
    assert (a, sg.optionalSkill, URIRef(E + "skill/stats")) in g
    assert (b, sg.broaderOccupation, a) in g
    assert (URIRef(E + "skill/sparql"), sg.broaderSkill, URIRef(E + "skill/ql")) in g
    assert (URIRef(E + "skill/sparql"), sg.inGroup, URIRef(E + "isced-f/0613")) in g
    # the missing broader skill is not linked
    assert not list(g.triples((URIRef(E + "skill/ql"), sg.broaderSkill, None)))


def test_slug_keeps_c_family_apart():
    assert len({to_rdf.slug(n) for n in ["C", "C++", "C#"]}) == 3


def test_software_identifier_collision_is_an_error():
    rows = [
        {
            "O*NET-SOC Code": "15-2051.00",
            "Workplace Example": n,
            "Element ID": "2.E.1",
            "Element Name": "x",
            "Hot Technology": "N",
            "In Demand": "N",
        }
        for n in ("Foo Bar", "foo-bar")
    ]
    with pytest.raises(ValueError):
        to_rdf.add_onet_software(Graph(), rows)


def test_ratings_skip_suppressed_rows():
    base = {"O*NET-SOC Code": "15-2051.00", "Element ID": "2.A.1.a", "Element Name": "Reading Comprehension"}
    rows = [
        dict(base, **{"Scale ID": "IM", "Data Value": "4.00", "Recommend Suppress": "N"}),
        dict(base, **{"Scale ID": "LV", "Data Value": "4.50", "Recommend Suppress": "Y"}),
    ]
    g = Graph()
    stats = to_rdf.add_onet_ratings(g, rows, "O*NET essential skills")
    assert stats == {"IM": 1, "suppressed": 1}
    assert len(list(g.triples((None, to_rdf.SG.level, None)))) == 0


def test_crosswalk_reads_past_metadata_and_keeps_slice_occupations(tmp_path):
    csv_text = (
        "Mapping project name,ESCO-O*NET Crosswalk,,,,,\n,,,,,,\n"
        "O*NET Id,O*NET Title,O*NET Description,ESCO or ISCO URI,ESCO or ISCO Title,ESCO or ISCO Description,Type of Match\n"
        f"15-2051.00,Data Scientists,d,{E}occupation/a,analyst,d,exactMatch\n"
        f"15-2041.00,Statisticians,d,{E}occupation/zzz,other,d,closeMatch\n"
        f"11-1031.00,Legislators,d,{E}isco/C1111,Legislators,d,exactISCO\n"
    )
    path = tmp_path / "x.csv"
    path.write_text(csv_text)
    g = Graph()
    stats = to_rdf.add_crosswalk(g, to_rdf.read_crosswalk(path), {E + "occupation/a"})
    assert stats == {"exactMatch": 1}
