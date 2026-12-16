"""NL-to-SPARQL plumbing, answer scoring, the question set and RAG documents.

No LLM or embedding model: the LLM, executor and entity index are fakes.
"""

from pathlib import Path

import pytest

from skillgraph import reason
from skillgraph.config import ONTOLOGY, REAL_ONTOLOGY
from skillgraph.evaluate_qa import QUESTIONS, answer_set, best_column, f1, load_questions, norm_value
from skillgraph.nl2sparql import NL2SPARQL, Entity, schema_summary, with_prefixes
from skillgraph.rag_baseline import build_documents

FIXTURE = Path(__file__).parent / "fixtures" / "mini_real.ttl"


def test_norm_value_makes_numbers_booleans_and_text_comparable():
    assert norm_value(23.0) == norm_value("23") == "23"
    assert norm_value(3.749) == "3.75"
    assert norm_value(True) == norm_value("true") == norm_value("Yes") == "true"
    assert norm_value("Data Scientists") == norm_value("data scientists")


def test_answer_set_maps_iris_to_labels():
    assert answer_set(["http://x/a", "b"], {"http://x/a": "Alpha"}) == {"alpha", "b"}


def test_f1_and_best_column():
    assert f1({"a", "b"}, {"a"}) == pytest.approx(2 / 3)
    result = {"status": "ok", "columns": ["iri", "label"], "rows": [["http://x/1", "One"]], "labels": {}}
    score, values = best_column(result, {"one"})
    assert score == 1.0 and values == {"one"}
    assert best_column({"status": "error"}, {"one"}) == (0.0, set())


def test_with_prefixes_adds_only_missing_declarations():
    q = with_prefixes("PREFIX sg: <http://other#>\nSELECT * WHERE { ?s ?p ?o }")
    assert q.count("PREFIX sg:") == 1 and "PREFIX rdfs:" in q


def test_schema_summary_covers_the_ontology():
    s = schema_summary()
    for term in (
        "sg:EscoOccupation",
        "sg:requiresSkill",
        "sg:broaderSkill: sg:Skill -> sg:Skill (transitive)",
        "sg:importance",
    ):
        assert term in s


def test_question_set_is_well_formed():
    dev, test = load_questions("dev"), load_questions("test")
    assert (len(dev), len(test)) == (16, 32)
    ids = [q["id"] for q in dev + test]
    assert len(ids) == len(set(ids))
    assert all("?answer" in q["sparql"] for q in dev + test)
    assert QUESTIONS.exists()


class FakeLLM:
    def __init__(self, queries):
        self.queries = list(queries)
        self.prompts = []

    def json(self, prompt):
        self.prompts.append(prompt)
        if prompt.startswith("List the names"):
            return {"mentions": ["Ben"]}
        return {"sparql": self.queries.pop(0)}


class FakeExecutor:
    def __init__(self, results):
        self.results = list(results)
        self.ran = []

    def run(self, query):
        self.ran.append(query)
        return self.results.pop(0)


class FakeIndex:
    def lookup(self, mentions, per_mention=4):
        return [Entity("https://rithika-sr.github.io/skillgraph/ontology#Ben", "Ben", "person")]


OK = {"status": "ok", "columns": ["answer"], "rows": [["x"]], "labels": {}}


def test_entities_reach_the_prompt_and_no_repair_when_it_works():
    llm, ex = FakeLLM(["SELECT ?answer WHERE {}"]), FakeExecutor([OK])
    ans = NL2SPARQL(llm, ex, FakeIndex(), "SCHEMA").ask("Which skills does Ben have?")
    assert "'Ben' | person | <https://rithika-sr.github.io/skillgraph/ontology#Ben>" in llm.prompts[1]
    assert not ans.repaired and len(ex.ran) == 1


@pytest.mark.parametrize(
    "first",
    [{"status": "error", "error": "parse error"}, {"status": "ok", "columns": ["answer"], "rows": []}],
)
def test_one_repair_on_error_or_empty_result(first):
    llm, ex = FakeLLM(["SELECT bad", "SELECT ?answer WHERE {}"]), FakeExecutor([first, OK])
    ans = NL2SPARQL(llm, ex, FakeIndex(), "SCHEMA").ask("q")
    assert ans.repaired and ans.result == OK and len(ex.ran) == 2
    assert "SELECT bad" in llm.prompts[-1]


def test_without_entities_or_repair():
    llm, ex = FakeLLM(["SELECT bad"]), FakeExecutor([{"status": "error", "error": "x"}])
    ans = NL2SPARQL(llm, ex, FakeIndex(), "SCHEMA").ask("q", use_entities=False, repair=False)
    assert "(none given)" in llm.prompts[0] and not ans.repaired and len(ex.ran) == 1


def test_rag_documents_carry_the_graph_facts():
    store = reason.load([ONTOLOGY, REAL_ONTOLOGY, FIXTURE])
    reason.materialise(store)
    docs = build_documents(store)
    analyst = next(d for d in docs if d.startswith("ESCO occupation 'test analyst'"))
    assert "Essential skills (3)" in analyst and "exactMatch Test Analysts" in analyst
    dialect = next(d for d in docs if d.startswith("Skill 'a SPARQL dialect'"))
    assert "query languages" in dialect  # the inferred, transitive broader skill is in the text too
