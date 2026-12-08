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
- [x] **Phase 3** — Define an ontology (classes, properties) with OWL and run a reasoner
- [x] **Phase 4** — Validate data with SHACL shapes
- [ ] **Phase 5** — Reasoning with owlready2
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
| [Q2](queries/02_role_requirements.rq) | What does each role require, and who holds it? | DE: Python, SQL (Ada) · KE: Python, RDF, SPARQL (Ben) ¹ |
| [Q3](queries/03_skill_gap.rq) | Which skills is each person missing for their role? | Ben → SPARQL |
| [Q4](queries/04_courses_for_gap.rq) | Which courses teach those missing skills? | Ben → SPARQL → Intro to SPARQL |
| [Q5](queries/05_shared_role_skills.rq) | Which skills do both roles require? | Python ¹ (no rows in Phase 2, which was correct then) |
| [Q6](queries/06_skill_count_per_role.rq) | How many skills does each role require? | KE 3, DE 2 ¹ |

¹ Updated in Phase 3, when Python was added to Knowledge Engineer's required skills.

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

**An empty result can be the right answer.** In Phase 2, Q5 returned no rows because Data Engineer and
Knowledge Engineer shared no skills. That told me something true about the data; it wasn't a bug.

**rdflib basics.** `Graph().parse("file.ttl")` loads the triples, and `g.query(text)` runs SPARQL. Each result
row holds rdflib terms (`URIRef`, `Literal`), which `str()` converts to plain text. A value an `OPTIONAL`
didn't match comes back as `None`.

### Phase 3 — An OWL ontology and a reasoner

[`ontology/skillgraph.owl.ttl`](ontology/skillgraph.owl.ttl) defines the schema: 8 classes and 6 object
properties, each with an `rdfs:label` and `rdfs:comment`. [`notebooks/03_owl_reasoning.ipynb`](notebooks/03_owl_reasoning.ipynb)
inspects it with owlready2, runs the owlrl reasoner over ontology + data, and compares the graph before and after.
The data file got a small, clearly marked enrichment (skill subclasses, prerequisite links, Python for
Knowledge Engineer, and an untyped course) so the reasoner has something to show.

**Schema vs facts (TBox vs ABox).** The ontology describes *kinds* of things and the rules connecting them
("`hasSkill` links a Person to a Skill"). The data describes *specific* things ("Ben has RDF"). Keeping them in
separate files means the same schema can check and enrich any dataset.

**Classes vs individuals.** `Person` and `SemanticWebSkill` are classes (categories); `Ben` and `RDF` are
individuals (members). `rdfs:subClassOf` builds a hierarchy: every `SemanticWebSkill` is also a `Skill`.

**RDFS vs OWL.** RDFS gives the basics: classes, subclasses, domain and range. OWL builds on it with richer
rules: transitive and inverse properties, `someValuesFrom` restrictions, and class definitions using
`equivalentClass`. More rules mean more facts a reasoner can derive.

**What the reasoner derived from 112 written triples** (it added 279, mostly OWL bookkeeping):

| Rule | We wrote | Reasoner added |
|---|---|---|
| Defined class: `SemanticWebRole ≡ Role ⊓ ∃requiresSkill.SemanticWebSkill` | no members | Knowledge Engineer is a `SemanticWebRole`; `SemanticWebRole ⊑ Role` |
| `prerequisiteOf` is transitive | Python → RDF, SQL → SPARQL | Python → SPARQL |
| `requires` is the inverse of `prerequisiteOf` | SPARQL requires RDF | RDF → SPARQL, and the reverse of every link |
| Domain of `teaches` is `Course` | RDF Fundamentals teaches RDF (no type) | RDF Fundamentals is a `Course` |
| Subclass + domain/range | (8 `Person`/`Role`/`Skill` types deleted on purpose) | all 8 recovered |

**Domain and range are inference rules, not checks.** Saying `teaches` has domain `Course` doesn't reject a
non-course that teaches something; it *concludes* that it is a course. Checking data against rules is a job for
SHACL (Phase 4).

**Defined classes classify for you.** Because `SemanticWebRole` uses `owl:equivalentClass`, its condition is both
necessary and sufficient, so any role that meets it is put in the class automatically. With `rdfs:subClassOf`
instead, the reasoner could only go the other way (members of the class must meet the condition).

**Open-world assumption.** For a reasoner, a fact that isn't stated is *unknown*, not false. It never concludes
"Data Engineer is not a Semantic Web role" or "Ben doesn't know SPARQL", only that nobody said so. My Phase 2
skill-gap query uses `FILTER NOT EXISTS`, which is a *closed-world* question ("not recorded" = "missing"). That's the
right tool for a gap report, as long as the result reads as "skills Ben's profile doesn't show".

**Inference changes what queries can see.** [`queries/07_learning_path.rq`](queries/07_learning_path.rq) finds the
prerequisites of a person's missing skills that they don't have yet. On the raw data it only sees prerequisite links
written by hand; after reasoning it also sees the transitive and inverse ones. For Ben the answer is the same either
way: learn SQL before SPARQL.

**Reasoners and Java.** owlready2's built-in reasoners (HermiT, Pellet) need Java. I used **owlrl**, a pure-Python
reasoner for the OWL 2 RL profile. OWL 2 RL is a subset of OWL that can be run as forward-chaining rules: it applies
rules until no new triples appear. It covers everything this ontology uses. HermiT supports all of OWL 2 DL, so it can
handle definitions that rules can't express.

### Phase 4 — Validating the data with SHACL

[`ontology/skillgraph.shapes.ttl`](ontology/skillgraph.shapes.ttl) holds four SHACL shapes (Person, Role, Course, Skill)
plus a SPARQL-based rule. [`data/broken_examples.ttl`](data/broken_examples.ttl) holds five deliberately bad records.
[`notebooks/04_shacl_validation.ipynb`](notebooks/04_shacl_validation.ipynb) validates both with pySHACL and compares
validating with and without owlrl reasoning first. The real data conforms in both cases.

**OWL infers, SHACL validates.** The OWL ontology answers "what follows from this data?" under the open world,
so missing facts are just unknown. SHACL answers "does this data meet my rules?" under the closed world, so a
missing role is an error. The same schema idea ("hasSkill points at a Skill") means different things in each:
OWL's `rdfs:range` *infers* the value is a Skill, while SHACL's `sh:class` *checks* that it already says so.

**Shapes.** A **node shape** is a set of rules for one kind of node. Its **target** says which nodes to check:
`sh:targetClass sg:Person` checks every instance of Person. Inside it, each **property shape** (`sh:property`,
with an `sh:path`) constrains the values of one property:

| Constraint | Meaning | Used for |
|---|---|---|
| `sh:minCount` / `sh:maxCount` | how many values the property must have | exactly one label, at least 2 required skills |
| `sh:class` | every value must be an instance of this class | `hasSkill` values must be Skills |
| `sh:datatype` | every value must be a literal of this datatype | labels must be `xsd:string` |
| `sh:sparql` | a SPARQL query that returns one row per problem | a skill can't be its own prerequisite |

**Severity.** Every result has a severity: `sh:Violation` (the default), `sh:Warning` or `sh:Info`. I made
"person has no skills" a Warning. Under the SHACL standard *any* result makes `conforms` false; pySHACL's
`allow_warnings=True` lets Warnings through.

**The report is data too.** pySHACL returns the validation report as an RDF graph. Each result has a focus node,
path, value, severity and message, so I could turn it into a pandas table with a few lines of Python.

**Targets only see what is written.** Ghost has no role, but was written without `a sg:Person`, so
`PersonShape` never selected it. SHACL only checks the nodes a target picks out.

**Reasoning before validating changes the answer in both directions:**

| Record | Problem | Without reasoning | With reasoning |
|---|---|---|---|
| Eve | no role (Violation), no skills (Warning) | caught | caught |
| DataAnalyst | requires a Course instead of a Skill | **caught** | missed: range of `requiresSkill` makes IntroToSPARQL a Skill |
| MysteryCourse | no label | caught | caught |
| OWL | prerequisite of itself (SPARQL constraint) | caught | caught |
| Ghost | no role, and untyped | missed: not targeted | **caught**: domain of `hasSkill` makes Ghost a Person |

On the real data both runs conform, but with reasoning `CourseShape` also checks RDF Fundamentals, whose Course
type is only inferred. So: validate the raw data for type checks like `sh:class`, and reason first when targets
depend on inferred types. To make OWL itself reject "a course used as a skill", the ontology would need
`sg:Course owl:disjointWith sg:Skill`.

