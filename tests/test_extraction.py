"""Metrics, benchmark loading, candidate merging, reranker parsing and mention quads.

No model, LLM or network: the index and the LLM are small fakes.
"""

import pytest
from pyoxigraph import Store

from skillgraph import extraction, mentions
from skillgraph.evaluate_extraction import reciprocal_rank, rp_at_k, score_rankings, score_sets
from skillgraph.skill_index import Example, load_split, norm


def test_norm_ignores_case_punctuation_and_odd_spaces():
    assert norm("Coffee, tea, cocoa and spice products") == norm("coffee tea cocoa and spice products")
    assert norm("apply quality standards\xa0to X") == "apply quality standards to x"


def test_rp_at_k_divides_by_the_smaller_of_k_and_gold():
    assert rp_at_k(["a", "b", "c"], {"a"}, 5) == 1.0  # one gold skill: finding it is perfect
    assert rp_at_k(["a", "x"], {"a", "b"}, 1) == 1.0
    assert rp_at_k(["x", "a", "b"], {"a", "b"}, 2) == 0.5


def test_reciprocal_rank():
    assert reciprocal_rank(["x", "y", "a"], {"a"}) == pytest.approx(1 / 3)
    assert reciprocal_rank(["x"], {"a"}) == 0.0


def test_score_rankings_and_sets():
    ex = [Example("s1", {"a"}), Example("s2", {"b", "c"})]
    scores = score_rankings(ex, [["a"], ["x", "b"]])
    assert scores["RP@1"] == 0.5 and scores["MRR"] == pytest.approx(0.75)
    sets = score_sets(ex, [["a", "z"], ["b"]])
    assert (sets["precision"], sets["recall"]) == (pytest.approx(2 / 3), pytest.approx(2 / 3))


def test_load_split_keeps_only_esco_labels(tmp_path):
    (tmp_path / "tech_validation_annotations.csv").write_text(
        "sentence,span,sub_span,label\n"
        "django postgresql redis,django,,LABEL NOT PRESENT\n"
        "django postgresql redis,postgresql,,PostgreSQL\n"
        "nice office,office,,UNDERSPECIFIED\n"
    )
    examples = load_split("validation", tmp_path)
    assert [(e.sentence, e.gold) for e in examples] == [("django postgresql redis", {"postgresql"})]


class FakeIndex:
    """Five skills; search returns fixed hits per query text."""

    labels = ["PostgreSQL", "SQL", "Python", "work in teams", "Java"]
    skills = [{"label": lbl, "description": f"About {lbl}.", "uri": f"u:{n}"} for n, lbl in enumerate(labels)]
    hits = {
        "postgres": [(0, 0.9), (1, 0.5)],
        "teamwork": [(3, 0.8)],
        "the sentence": [(2, 0.6), (1, 0.4), (4, 0.1)],
    }

    def search(self, texts, k=100):
        return [self.hits.get(t, [])[:k] for t in texts]


class FakeLLM:
    def __init__(self, phrases, selected):
        self.answers = {"skills": phrases, "selected": selected}

    def json(self, prompt):
        key = "selected" if "candidate numbers" in prompt else "skills"
        return {key: self.answers[key]}


def test_candidates_put_phrase_hits_first_and_keep_best_score():
    ranked = [i for i, _ in extraction.candidates(FakeIndex(), "the sentence", ["postgres", "teamwork"])]
    assert ranked == [0, 3, 1, 2, 4]  # phrase hits (0, 3, 1) before sentence-only hits (2, 4)


def test_rerank_puts_chosen_first_and_ignores_bad_numbers():
    llm = FakeLLM(["postgres", "teamwork"], [2, 99, "x", 2, 1])
    ranking, chosen = extraction.rerank_rank(FakeIndex(), llm, "the sentence")
    # numbers 2 and 1 of the shortlist [0, 3, 1, 2, 4], kept in retrieval order
    assert chosen == [0, 3]
    assert ranking == [0, 3, 1, 2, 4]


def test_rerank_with_nothing_found_keeps_retrieval_order():
    ranking, chosen = extraction.rerank_rank(FakeIndex(), FakeLLM([], []), "the sentence")
    assert chosen == [] and ranking == [2, 1, 4]


def test_mention_quads_live_in_one_named_graph_with_provenance():
    quads = mentions.mention_quads([("Use SQL daily.", ["u:1", "u:0"])], "run-x", "test run", "2026-01-01")
    store = Store()
    store.extend(quads)
    assert {q.graph_name.value for q in quads} == {
        "https://rithika-sr.github.io/skillgraph/id/graph/extracted/run-x"
    }
    q = """PREFIX sg: <https://rithika-sr.github.io/skillgraph/ontology#> PREFIX prov: <http://www.w3.org/ns/prov#>
           SELECT ?skill ?rank WHERE { GRAPH ?g { ?m sg:mentionedSkill ?skill ; sg:rank ?rank ;
           prov:wasGeneratedBy ?run . ?run a sg:ExtractionRun } } ORDER BY ?rank"""
    assert [(r["skill"].value, int(r["rank"].value)) for r in store.query(q)] == [("u:1", 1), ("u:0", 2)]


def test_run_id_changes_with_the_model():
    assert mentions.run_id("a", "bge:label") != mentions.run_id("b", "bge:label")


def _shacl(quads) -> bool:
    return mentions.validate(quads)[0]


def test_mention_shapes_accept_writer_output_and_reject_missing_provenance():
    quads = mentions.mention_quads([("Use SQL daily.", ["u:1"])], "run-x", "test run", "2026-01-01")
    assert _shacl(quads)
    no_prov = [q for q in quads if not q.predicate.value.endswith("wasGeneratedBy")]
    assert not _shacl(no_prov)


def test_ollama_url_accepts_the_forms_ollama_host_takes():
    from skillgraph.extraction import ollama_url

    assert ollama_url("") == "http://127.0.0.1:11434/api/chat"
    assert ollama_url("0.0.0.0") == "http://127.0.0.1:11434/api/chat"
    assert ollama_url("0.0.0.0:8080") == "http://127.0.0.1:8080/api/chat"
    assert ollama_url("http://host.docker.internal:11434/") == "http://host.docker.internal:11434/api/chat"
    assert ollama_url("https://llm.example.org") == "https://llm.example.org/api/chat"
