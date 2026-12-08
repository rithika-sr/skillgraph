# SkillGraph

**A knowledge graph of people, roles, skills and courses that uses OWL reasoning and SHACL validation to find a person's skill gap and recommend a course to close it.**

[![SkillGraph: interactive graph of people, roles, skills and courses](docs/skillgraph.png)](https://rithika-sr.github.io/skillgraph/skillgraph.html)

**[▶ Open the interactive graph](https://rithika-sr.github.io/skillgraph/skillgraph.html)**: hover over nodes and edges for details, drag to rearrange.

## The headline demo

Ben is a **Knowledge Engineer**. The role requires RDF, SPARQL and Python; Ben's profile shows RDF and Python.

1. A SPARQL query ([`03_skill_gap.rq`](queries/03_skill_gap.rq)) finds the gap: **Ben is missing SPARQL**.
2. One more hop ([`04_courses_for_gap.rq`](queries/04_courses_for_gap.rq)) recommends a course: **Intro to SPARQL** teaches it.
3. After OWL reasoning, a learning-path query ([`07_learning_path.rq`](queries/07_learning_path.rq)) adds that
   SPARQL builds on SQL, so **Ben should learn SQL first**.

In the graph above, that path is the thick dark line: Ben → Knowledge Engineer → SPARQL ← Intro to SPARQL.

## What this project shows

| Topic | Where | In one line |
|---|---|---|
| **RDF modelling** | [`data/skillgraph.ttl`](data/skillgraph.ttl) | Facts as subject–predicate–object triples in Turtle, with URIs for things and literals for values |
| **SPARQL** | [`queries/`](queries/), [notebook 02](notebooks/02_sparql_queries.ipynb) | Triple patterns, joins on shared variables, `FILTER NOT EXISTS`, `OPTIONAL`, `GROUP BY` |
| **OWL ontology + reasoning** | [`ontology/skillgraph.owl.ttl`](ontology/skillgraph.owl.ttl), [notebook 03](notebooks/03_owl_reasoning.ipynb) | Class hierarchy, domain/range, transitive and inverse properties, a defined class the reasoner fills in, disjoint classes |
| **SHACL validation** | [`ontology/skillgraph.shapes.ttl`](ontology/skillgraph.shapes.ttl), [notebook 04](notebooks/04_shacl_validation.ipynb) | Node and property shapes, cardinality, class and datatype checks, a SPARQL constraint, severities; tested against [deliberately broken data](data/broken_examples.ttl) |
| **HermiT vs owlrl** | [notebook 05](notebooks/05_owlready2_reasoning.ipynb) | A tableau OWL 2 DL reasoner vs a rule-based OWL 2 RL one: same answers here, different behaviour on contradictions and "or" |
| **Open vs closed world** | notebooks 03–05 | OWL treats missing facts as unknown and infers; SHACL treats them as missing and reports. Reasoning before validating can both reveal and hide errors |
| **Visualization** | [`src/visualize.py`](src/visualize.py), [notebook 06](notebooks/06_visualization.ipynb) | The reasoned graph filtered and styled with pyvis: inferred facts dashed, the skill gap highlighted |

**Stack:** Python · [rdflib](https://rdflib.readthedocs.io/) · [owlrl](https://owl-rl.readthedocs.io/) ·
[owlready2](https://owlready2.readthedocs.io/) + HermiT · [pySHACL](https://github.com/RDFLib/pySHACL) ·
[pyvis](https://pyvis.readthedocs.io/) · pandas · Jupyter

## How to run

```bash
git clone https://github.com/rithika-sr/skillgraph.git
cd skillgraph
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
jupyter notebook notebooks/
```

Open the notebooks in order. All of them are pure Python except **05**, which runs the HermiT reasoner and needs
Java (for example `brew install openjdk` on macOS).

To regenerate the interactive graph and its screenshot:

```bash
python src/visualize.py                                              # writes docs/skillgraph.html
pip install -r requirements-dev.txt && playwright install chromium   # once, for screenshots
python src/screenshot.py                                             # writes docs/skillgraph.png
```

## Project layout

```
data/        RDF data (Turtle): the real graph and deliberately broken examples
ontology/    OWL ontology (the schema) and SHACL shapes (the validation rules)
queries/     SPARQL queries (.rq), each with a comment explaining it
notebooks/   One notebook per phase, with outputs saved
src/         visualize.py (builds the pyvis graph) and screenshot.py
docs/        The interactive graph and screenshot, published with GitHub Pages
```

## Roadmap

- [x] **Phase 1** — Repo setup + a hand-written Turtle file (30 triples)
- [x] **Phase 2** — Load and query the graph with rdflib + SPARQL
- [x] **Phase 3** — Define an ontology (classes, properties) with OWL and run a reasoner
- [x] **Phase 4** — Validate data with SHACL shapes
- [x] **Phase 5** — Reasoning with owlready2 and HermiT, plus disjointness
- [x] **Phase 6** — Interactive visualization with pyvis, and a recruiter-friendly README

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
properties in Phase 3 (15 classes since Phase 7 added more skill areas), each with an `rdfs:label` and `rdfs:comment`. [`notebooks/03_owl_reasoning.ipynb`](notebooks/03_owl_reasoning.ipynb)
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

**What the reasoner derived from 158 written triples** (it added 346, mostly OWL bookkeeping; the counts include the ontology additions from Phases 5 and 7):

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
handle definitions that rules can't express. Phase 5 runs HermiT on the same data and gets identical results.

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
depend on inferred types. To make OWL itself reject "a course used as a skill", the ontology needs
`sg:Course owl:disjointWith sg:Skill`. Phase 5 adds that axiom.

### Phase 5 — HermiT, disjointness and consistency

The ontology now states my Phase 1 modelling decision as an axiom: `sg:Course owl:disjointWith sg:Skill`.
It also declares `owl:AllDisjointClasses` for Person, Role, Skill and Course, so no individual can be two of them.
[`notebooks/05_owlready2_reasoning.ipynb`](notebooks/05_owlready2_reasoning.ipynb) runs **HermiT** through owlready2's
`sync_reasoner()` (Java is now installed) and compares it with owlrl from Phase 3.

**Same answers on the real data.** HermiT and owlrl agree on all 24 facts compared: the defined class, the types
inferred from domain, and the transitive and inverse prerequisite links. Everything the real data needs is inside OWL 2 RL.

**Disjointness turns a silent fix into a contradiction.** Before Phase 5, "DataAnalyst requires IntroToSPARQL" made the
reasoner conclude IntroToSPARQL is *also* a Skill (open world: find a reading that works). Now Course and Skill can't
overlap, so no reading works, and the ontology is **inconsistent**.

**Consistency vs validity.**
- *Consistent* (OWL) means the axioms and facts don't contradict each other: at least one possible world makes them all true.
- *Valid* (SHACL) means the data meets my rules about what must be recorded.

Eve with no role is consistent but invalid. IntroToSPARQL being a Course and a Skill is a contradiction, so the data
isn't consistent.

**One contradiction breaks everything.** In classical logic a contradiction implies every statement, so every inference
becomes meaningless. HermiT raises `OwlReadyInconsistentOntologyError` and returns no results at all, even for records
unrelated to the clash. Its message is empty: it proves there's a contradiction, not where. Removing one broken record
at a time showed DataAnalyst was the cause.

**The two reasoners report it differently.** HermiT refuses to continue. owlrl applies its disjointness rule, adds an error
triple that names IntroToSPARQL, and keeps going.

**SHACL needs a consistency check first.** The Phase 4 "with reasoning" SHACL report didn't change: pySHACL runs owlrl
but ignores its error triples, so DataAnalyst still passes `sh:class sg:Skill`. The fix is in the pipeline:
check consistency with the reasoner, stop if it fails, then validate.

**OWL 2 DL vs OWL 2 RL, tableau vs rules.**

| | owlrl | HermiT |
|---|---|---|
| Language | OWL 2 RL, a subset chosen so that rules can do the reasoning | OWL 2 DL, the full decidable language |
| Method | forward chaining: apply if-then rules until nothing new appears | tableau (hypertableau): try to build a model, branching on every "or", and fail if every branch clashes |
| Strengths | simple, pure Python, scales to large data, keeps going on errors | complete for OWL 2 DL: unions, reasoning by cases, full class classification |
| Weakness | misses inferences outside RL | needs Java, can be slow on big or very expressive ontologies, all-or-nothing on contradictions |

**HermiT can reason by cases; owlrl can't.** In the notebook I typed a demo skill Datalog as
`ProgrammingSkill ⊔ QuerySkill` ("one or the other, not saying which"). HermiT concludes Datalog is a Skill,
because both branches lead there. owlrl only knows it's a `Thing`, because no rule matches a union type.

**When to use which.** Use a rule reasoner (owlrl, or a triple store's built-in RL/RDFS reasoning) for large data and
pipelines that must keep running. Use a DL reasoner (HermiT) while designing an ontology, to classify classes, check
consistency and catch modelling mistakes. Either way, check consistency before trusting inferences or validating with them.

### Phase 6 — Making an RDF graph readable

[`src/visualize.py`](src/visualize.py) loads the ontology and data, runs owlrl, and builds the pyvis page
[`docs/skillgraph.html`](docs/skillgraph.html), published with GitHub Pages. [`src/screenshot.py`](src/screenshot.py)
captures it with headless Chromium (Playwright). [Notebook 06](notebooks/06_visualization.ipynb) runs the build and explains it.

**Most of a reasoned graph isn't worth drawing.** Reasoning turned 158 triples into 504, but only 17 are relationships
between individuals. The rest are classes, blank nodes, `owl:Thing`, `owl:sameAs` and other bookkeeping. Filtering to
our own individuals and five properties is what makes the picture readable. I also left out `requires`, because it's
the inverse of `prerequisiteOf` and would draw every link twice.

**Every visual channel has one job.**
- *Colour* shows class, using the first six slots of a colour-blind-checked palette in fixed order.
- *Shape* repeats the top-level kind (Person, Role, Course, Skill), so identity never depends on colour alone.
- *Line style* shows where a fact came from: solid = written, dashed = inferred, on edges and on node borders.
- *Weight and darkness* mark the one thing to see first: Ben's skill gap.

Edges stay neutral grey so they don't compete with node colours.

**The highlight comes from a query.** The gap path is the Phase 2 skill-gap pattern run inside the script,
not a list of node names. Change the data and the highlight follows.

**Tooltips carry the detail; labels stay short.** Hovering a node shows its label, its types (marking inferred ones)
and the class's `rdfs:comment`. Hovering an edge shows the property's comment and whether it was written or inferred.

**Small fixes matter.**
- pyvis loads Bootstrap, so the legend needed unique class names.
- pyvis's `font_color` option silently overwrote per-node fonts.
- White label backgrounds stop edges from crossing out text.
- A fixed layout seed makes the screenshot reproducible.
