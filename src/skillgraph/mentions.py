"""Put extracted skills into the graph, marked as extracted.

    python -m skillgraph.mentions            # write data/build/mentions.nq
    python -m skillgraph.mentions --demand   # + what the ads ask for, joined with ESCO

Runs the extractor (extract + rerank, the setup chosen on validation) over
the TECH test sentences. Each skill the reranker chooses becomes a
sg:SkillMention with its rank, linked to the sentence and to the run that
produced it. All of it goes in one named graph per run, so published facts
(ESCO, O*NET) and extracted ones never mix: a query sees the extracted facts
only when it asks for that graph.
"""

from __future__ import annotations

import argparse
import hashlib
from datetime import date

from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, RdfFormat, Store

from .config import BUILD
from .extraction import EXTRACT_PROMPT, RERANK_PROMPT, Ollama, rerank_rank
from .skill_index import SkillIndex, load_skills, load_split

SG = "https://rithika-sr.github.io/skillgraph/ontology#"
SGR = "https://rithika-sr.github.io/skillgraph/id/"
RDF_TYPE = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
RDFS_LABEL = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
PROV = "http://www.w3.org/ns/prov#"
XSD = "http://www.w3.org/2001/XMLSchema#"


def sg(name: str) -> NamedNode:
    """The SkillGraph ontology term with this local name."""
    return NamedNode(SG + name)


def run_id(llm_model: str, embed: str) -> str:
    """Same models and prompts -> same run identifier, so reruns overwrite, not duplicate."""
    h = hashlib.sha1(f"{llm_model}|{embed}|{EXTRACT_PROMPT}|{RERANK_PROMPT}".encode()).hexdigest()[:10]
    return f"run-{h}"


def mention_quads(results: list[tuple[str, list[str]]], run: str, label: str, started: str) -> list[Quad]:
    """results: (sentence, chosen ESCO skill URIs best first) for each sentence."""
    graph = NamedNode(f"{SGR}graph/extracted/{run}")
    activity = NamedNode(f"{SGR}{run}")
    quads = [
        Quad(activity, RDF_TYPE, sg("ExtractionRun"), graph),
        Quad(activity, RDFS_LABEL, Literal(label), graph),
        Quad(
            activity,
            NamedNode(PROV + "startedAtTime"),
            Literal(started, datatype=NamedNode(XSD + "date")),
            graph,
        ),
    ]
    for sentence, uris in results:
        sid = hashlib.sha1(sentence.encode()).hexdigest()[:12]
        snode = NamedNode(f"{SGR}sentence/{sid}")
        quads += [
            Quad(snode, RDF_TYPE, sg("JobAdSentence"), graph),
            Quad(snode, sg("text"), Literal(sentence), graph),
        ]
        for rank, uri in enumerate(uris, 1):
            m = NamedNode(f"{SGR}mention/{run}/{sid}/{rank}")
            quads += [
                Quad(m, RDF_TYPE, sg("SkillMention"), graph),
                Quad(m, sg("inSentence"), snode, graph),
                Quad(m, sg("mentionedSkill"), NamedNode(uri), graph),
                Quad(m, sg("rank"), Literal(str(rank), datatype=NamedNode(XSD + "integer")), graph),
                Quad(m, NamedNode(PROV + "wasGeneratedBy"), activity, graph),
            ]
    return quads


def validate(quads: list[Quad]) -> tuple[bool, str]:
    """SHACL check of the mentions (graph names dropped: shapes look at triples)."""
    import pyshacl
    from rdflib import Graph

    from .config import REAL_ONTOLOGY, REAL_SHAPES

    nt = "\n".join(f"{q.subject} {q.predicate} {q.object} ." for q in quads)
    conforms, _, text = pyshacl.validate(
        Graph().parse(data=nt, format="nt"),
        shacl_graph=Graph().parse(REAL_SHAPES),
        ont_graph=Graph().parse(REAL_ONTOLOGY),
        inference="none",
    )
    return conforms, text


DEMAND_SKILLS = """
PREFIX sg: <https://rithika-sr.github.io/skillgraph/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?skill (COUNT(DISTINCT ?sentence) AS ?sentences) WHERE {
  GRAPH ?g { ?m sg:mentionedSkill ?skill ; sg:inSentence ?sentence }
} GROUP BY ?skill ORDER BY DESC(?sentences) LIMIT 15
"""

# Join extracted facts (named graph) with published ones (default graph):
# which ESCO occupations in the slice have the largest share of their
# essential skills asked for in these ads? A mention counts for a required
# skill directly or through ESCO's hierarchy (Java -> computer programming),
# the same "via narrower" rule as the gap report. Without the hierarchy, an
# occupation that lists 35 languages one by one beats "software developer",
# which just says "computer programming".
DEMAND_OCCUPATIONS = """
PREFIX sg: <https://rithika-sr.github.io/skillgraph/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?label (COUNT(DISTINCT ?req) AS ?essential) (COUNT(DISTINCT ?hit) AS ?asked)
WHERE {
  ?occ a sg:EscoOccupation ; rdfs:label ?label ; sg:requiresSkill ?req .
  OPTIONAL {
    { GRAPH ?g { ?m sg:mentionedSkill ?req } }
    UNION
    { GRAPH ?g { ?m sg:mentionedSkill ?narrower } ?narrower sg:broaderSkill ?req }
    BIND(?req AS ?hit)
  }
} GROUP BY ?label ORDER BY DESC(?asked / ?essential) DESC(?asked) LIMIT 10
"""


def main() -> None:
    """Extract skills from the TECH test sentences and write them to data/build/mentions.nq.

    With --demand, also print the skills and occupations the ads ask for most.
    """
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5:7b")
    ap.add_argument("--embed", default="bge:label")
    ap.add_argument("--demand", action="store_true")
    args = ap.parse_args()

    model_key, variant = args.embed.split(":")
    index = SkillIndex(load_skills(), model_key, variant)
    llm = Ollama(args.model)
    examples = load_split("test")
    results = []
    for e in examples:
        _, chosen = rerank_rank(index, llm, e.sentence)
        results.append((e.sentence, [index.skills[i]["uri"] for i in chosen]))

    run = run_id(args.model, args.embed)
    label = f"extract + rerank, {args.model} with {args.embed} retrieval, TECH test sentences"
    quads = mention_quads(results, run, label, date.today().isoformat())
    conforms, report = validate(quads)
    if not conforms:
        raise SystemExit("STOP: extracted mentions fail SHACL\n" + report[:3000])
    store = Store()
    store.extend(quads)
    out = BUILD / "mentions.nq"
    store.dump(str(out), format=RdfFormat.N_QUADS)
    n = sum(len(u) for _, u in results)
    print(
        f"{len(results)} sentences, {n} skill mentions, {len(quads):,} quads -> {out} "
        f"({llm.calls} new LLM calls)"
    )

    if args.demand:
        from .pipeline import open_store

        graph, _ = open_store()
        graph.load(path=str(out), format=RdfFormat.N_QUADS)
        labels = {s["uri"]: s["label"] for s in load_skills()}
        print("\nSkills these ads ask for most (sentences):")
        for r in graph.query(DEMAND_SKILLS):
            print(f"  {int(r['sentences'].value):3}  {labels.get(r['skill'].value, r['skill'].value)}")
        print("\nESCO occupations with the largest share of essential skills asked for in the ads:")
        for r in graph.query(DEMAND_OCCUPATIONS):
            asked, essential = int(r["asked"].value), int(r["essential"].value)
            print(f"  {asked / essential:5.0%}  {asked:2}/{essential:<2}  {r['label'].value}")
        in_default = graph.query(
            "ASK { ?m a <https://rithika-sr.github.io/skillgraph/ontology#SkillMention> }",
            default_graph=DefaultGraph(),
        )
        print(f"\nAny extracted mention in the default (published) graph? {bool(in_default)}")


if __name__ == "__main__":
    main()
