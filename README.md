# SkillGraph

A beginner knowledge graph + ontology project that models **people, skills, roles and learning resources**
and the relationships between them — built step by step to learn the Semantic Web stack.

**Stack:** [rdflib](https://rdflib.readthedocs.io/) · [owlready2](https://owlready2.readthedocs.io/) ·
[pySHACL](https://github.com/RDFLib/pySHACL) · [pyvis](https://pyvis.readthedocs.io/)

## Project layout

```
data/        RDF data files (Turtle .ttl): the facts in the graph
ontology/    The schema: classes, properties and rules (OWL)
queries/     SPARQL queries (.rq)
notebooks/   Jupyter notebooks for exploring and visualizing
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Roadmap

- [x] **Phase 1** — Repo setup + a hand-written Turtle file (30 triples)
- [ ] **Phase 2** — Load and query the graph with rdflib + SPARQL
- [ ] Phase 3 — Define an ontology (classes, properties) with OWL
- [ ] Phase 4 — Validate data with SHACL shapes
- [ ] Phase 5 — Reasoning with owlready2
- [ ] Phase 6 — Interactive visualization with pyvis

## What I learned

_Updated at the end of each phase._

### Phase 1 — Triples and Turtle

The data lives in [`data/skillgraph.ttl`](data/skillgraph.ttl): 2 people, 4 skills, 2 roles and 1 course,
30 triples in total.

**Everything is a triple.** A knowledge graph is a set of three-part statements:
*subject → predicate → object*, for example `sg:Ada sg:hasSkill sg:Python` ("Ada has the skill Python").
The graph appears when triples share nodes: Ada has Python, and the Data Engineer role requires Python,
so both point at the same `sg:Python` node.

**URIs vs literals.**
- A **URI** like `sg:Python` (short for `<http://example.org/skillgraph#Python>`) is a globally unique
  identifier for a *thing*. That thing can be the subject of more triples, and other datasets can link
  to it.
- A **literal** like `"Python"` is just a value: text, a number, a date. It can only be an object,
  never a subject. So `sg:Python rdfs:label "Python"` attaches a human-readable name to the node.

**Turtle syntax.**

| Syntax | Meaning |
|---|---|
| `@prefix sg: <...#> .` | Defines a shortcut so `sg:Ada` expands to a full URI |
| `a` | Shorthand for `rdf:type`, meaning "is an instance of" |
| `;` | Same subject, next predicate |
| `,` | Same subject and predicate, another object |
| `.` | Ends the statement |

So `sg:Ben sg:hasSkill sg:RDF , sg:Python .` is **two** triples. Counting triples with rdflib
(`len(Graph().parse(...))`) is a quick way to check that the file parses and says what I meant.

**Design decision: a course is not a skill.** A skill is something a person *has*; a course is something
that *teaches* a skill. They are different kinds of things, so they get different classes (`sg:Skill`,
`sg:Course`) linked by `sg:teaches`. If courses were modelled as skills, "what skills does Ben have?"
could return courses, and I couldn't cleanly ask "which courses teach the skills I'm missing?"

**Coming up in Phase 2:** the data already contains a gap to query. Ben (RDF, Python) wants to be a
Knowledge Engineer (needs RDF, SPARQL), so he is missing SPARQL, and `sg:IntroToSPARQL` teaches it.
