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
- [x] **Phase 2** — Load and query the graph with rdflib + SPARQL
- [ ] **Phase 3** — Define an ontology (classes, properties) with OWL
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

**This set up Phase 2:** the data already contained a gap to query. Ben (RDF, Python) is a Knowledge
Engineer (needs RDF, SPARQL), so he is missing SPARQL, and `sg:IntroToSPARQL` teaches it.

### Phase 2 — Querying the graph with SPARQL

Six queries live in [`queries/`](queries/) as `.rq` files. Each one starts with a comment explaining what it
asks and how it works. [`notebooks/02_sparql_queries.ipynb`](notebooks/02_sparql_queries.ipynb) loads the
graph with rdflib, runs every query, and shows the results as pandas tables.

| Query | Question | Result |
|---|---|---|
| [Q1](queries/01_people_skills.rq) | Who has which skills? | Ada: Python, SQL · Ben: Python, RDF |
| [Q2](queries/02_role_requirements.rq) | What does each role require, and who holds it? | DE: Python, SQL (Ada) · KE: RDF, SPARQL (Ben) |
| [Q3](queries/03_skill_gap.rq) | Which skills is each person missing for their role? | Ben → SPARQL |
| [Q4](queries/04_courses_for_gap.rq) | Which courses teach those missing skills? | Ben → SPARQL → Intro to SPARQL |
| [Q5](queries/05_shared_role_skills.rq) | Which skills do both roles require? | None (correct for this data) |
| [Q6](queries/06_skill_count_per_role.rq) | How many skills does each role require? | 2 each |

**Querying is pattern matching.** A SPARQL query is a triple pattern with blanks. `?person sg:hasSkill ?skill`
means "find every triple with `sg:hasSkill` in the middle". `SELECT` picks which blanks to return, and
`WHERE { ... }` holds the patterns that all have to match at once.

**Shared variables are joins.** When the same variable appears in two patterns, both have to match the same
node. Chaining patterns this way (person → role → skill → course) is how a query walks several hops
across the graph, like a JOIN in SQL. Mixing a fixed URI with a variable (`sg:DataEngineer sg:requiresSkill
?skill`) pins one end of the pattern.

**Absence needs `FILTER NOT EXISTS`.** A graph only stores what is true; there is no triple that says "Ben does
*not* have SPARQL". To find a gap, I list what a person *should* have, then drop the rows where
`{ ?person sg:hasSkill ?skill }` exists.

**`OPTIONAL` keeps rows that are partly missing.** Without it, a role nobody holds would disappear from Q2.
With it, the row stays and the holder column is empty.

**`GROUP BY` + `COUNT` aggregate rows.** The patterns first produce one row per (role, skill) pair;
`GROUP BY ?roleName` collapses them into one row per role, and `COUNT(?skill) AS ?numSkills` counts them.

**An empty result can be the right answer.** Q5 returns no rows because Data Engineer and Knowledge Engineer
share no skills. That tells me something true about the data; it isn't a bug.

**rdflib basics.** `Graph().parse("file.ttl")` loads the triples, and `g.query(text)` runs SPARQL. Each result
row holds rdflib terms (`URIRef`, `Literal`), which `str()` converts to plain text. A value an `OPTIONAL`
didn't match comes back as `None`.
