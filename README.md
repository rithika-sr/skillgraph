# SkillGraph

**Pick anyone and any role, get their skill gap and learning path, or run SPARQL in your browser.**
A knowledge graph of people, roles, skills and courses, built with RDF, OWL reasoning and SHACL validation.

**[▶ Open the SkillGraph Explorer](https://rithika-sr.github.io/skillgraph/)** · [classic view](https://rithika-sr.github.io/skillgraph/skillgraph.html)

[![Gap analysis in the SkillGraph Explorer: choosing a person and a target role highlights the missing skills, a learning path in prerequisite order, and courses](docs/demo.gif)](https://rithika-sr.github.io/skillgraph/)

## The headline demo

Choose **Ben** (a Knowledge Engineer) and the target role **AI Engineer**:

1. **Skill gap.** The role requires 8 skills; Ben's profile shows 2 (Python, Git). The gap is the closed-world question
   "required, but no `hasSkill`", the same pattern as [`03_skill_gap.rq`](queries/03_skill_gap.rq).
2. **Learning path.** Each missing skill pulls in its unmet prerequisites through the OWL reasoner's *transitive*
   `prerequisiteOf` links: Transformers needs PyTorch, which needs deep learning, which needs machine learning.
   The 11 steps are put in **topological order**, so nothing appears before what it builds on.
3. **Courses.** A greedy set cover picks **8 courses** that together teach every step.

Every person/role pair works, and the URL is shareable, e.g.
[`#gap=Chloe,DataScientist`](https://rithika-sr.github.io/skillgraph/#gap=Chloe,DataScientist).
The result is checked against an independent SPARQL calculation in [`src/check_explorer.py`](src/check_explorer.py).

<table>
<tr>
<td width="50%"><a href="https://rithika-sr.github.io/skillgraph/"><img src="docs/explorer.png" alt="Explorer: gap analysis for Ben and the AI Engineer role, with the learning path laid out top to bottom"></a></td>
<td width="50%"><a href="https://rithika-sr.github.io/skillgraph/"><img src="docs/sparql.png" alt="SPARQL console: an example query and its results table, running in the browser on Oxigraph"></a></td>
</tr>
<tr><td align="center">Gap analysis and learning path</td><td align="center">SPARQL console (Oxigraph in WebAssembly)</td></tr>
</table>

## On real data: ESCO + O*NET

The same ontology, reasoning and validation, run on two official skills classifications instead of hand-written data:

| Source | What's loaded |
|---|---|
| [ESCO](https://esco.ec.europa.eu/) (European Commission), via its public API | 78 ICT, data and statistics occupations (ISCO 25, 351, 2120), their 1,422 essential and 2,916 optional skill links, 880 skills with ESCO's skill hierarchy |
| [O\*NET 31.1](https://www.onetcenter.org/database.html) (US Department of Labor, CC BY 4.0) | all 1,016 occupations, 31,850 importance ratings and 31,693 level ratings, 8,753 named software products (2,387 flagged in-demand for an occupation) |
| [ESCO–O\*NET crosswalk](https://esco.ec.europa.eu/en/use-esco/other-crosswalks) (ESCO + US DOL) | 118 links: 66 of the 78 ESCO occupations get at least one O\*NET match |

**287K triples** (244K of data plus 42,934 `dcterms:source` links, one per resource), linked to the hand-written graph through its existing ESCO links (9 of its 12 land in this slice).
Real resources keep their official identifiers: ESCO URIs, and O\*NET OnLine pages for O\*NET occupations and skills.

**Results (measured on a laptop, Apple silicon):**

| | |
|---|---|
| Convert raw downloads to RDF | 6.1 s |
| SHACL validation of all 287K triples | 11.5 s, conforms (it caught two real modelling bugs first, below) |
| Reasoning with targeted SPARQL rules in [Oxigraph](https://github.com/oxigraph/oxigraph) | **1.3 s**, +14.7K facts |
| Reasoning with owlrl (full OWL 2 RL) | 136.6 s |
| Same facts? | **Yes:** both derive the same 168,294 facts about individuals ([`benchmark.py`](src/skillgraph/benchmark.py)) |

**A real gap analysis.** A synthetic sample profile ([`data/profiles/sample_analyst.ttl`](data/profiles/sample_analyst.ttl))
against ESCO's *data scientist*:

```
$ make gap
Essential skills (23): 8 held, 3 via narrower, 12 missing
  via narrower  query languages  (via SPARQL)
  missing       report analysis results
  ...
O*NET, through the crosswalk: Data Scientists (15-2051.00, exactMatch)
  Most important O*NET skills: Mathematics 4.38, Critical Thinking 4.25, Reading Comprehension 3.88 ...
  In-demand software (19), held / missing: Python held, PyTorch missing, Snowflake missing ...
Closest ESCO occupations: data analyst 54%, data scientist 48%, data quality specialist 33% ...
```

"Via narrower" is the reasoner at work: the profile lists SPARQL, ESCO says SPARQL's broader skill is *query languages*,
and `sg:broaderSkill` is transitive, so a chain of any length counts.

## Skills from job ads: LLM extraction, measured

Can a small local LLM read a job-ad sentence and say which ESCO skills it asks for? Scored on
**TECH** ([Decorte et al., 2022](https://ceur-ws.org/Vol-3218/RecSysHR2022-paper_4.pdf), CC BY 4.0): tech job-ad
sentences where annotators linked each skill mention to one of ESCO's 13,891 skills. The linking target is all of
ESCO v1.1.0, fetched from the ESCO API.

| Method (TECH test, 338 sentences, 583 gold skills) | RP@1 | RP@5 | RP@10 | MRR |
|---|---|---|---|---|
| Embedding retrieval: sentence vs ESCO labels ([bge-base-en-v1.5](https://huggingface.co/BAAI/bge-base-en-v1.5)) | 0.355 | 0.464 | 0.531 | 0.463 |
| LLM extracts skill phrases, each phrase retrieved | 0.414 | 0.507 | 0.601 | 0.523 |
| **+ LLM picks the matching ESCO skills from the top 20** | **0.450** | **0.591** | **0.643** | **0.574** |

The LLM is **Qwen2.5-7B running locally through [Ollama](https://ollama.com/)**: no API key, no cost, about
7 seconds a sentence on a laptop. Every choice (embedding model, label vs label + description, how to order the
LLM's picks) was made on the 75-sentence validation split; the test split was run once at the end
([`evaluate_extraction.py`](src/skillgraph/evaluate_extraction.py)). RP@K is R-precision at K: correct skills in
the top K divided by min(K, number of gold skills).

**Where the misses come from** ([`error_analysis.py`](src/skillgraph/error_analysis.py)): of 341 gold skills the
reranker didn't choose, 179 never reached its 20 candidates (a retrieval miss) and 162 were candidates it passed over.
Many "wrong" picks are near-synonyms the exact-label scoring counts as errors: *collaborate with engineers* for
*liaise with engineers*, *SQL* for *PostgreSQL*.

**Extracted facts go into the graph, labelled as extracted.** Each chosen skill becomes a `sg:SkillMention` that
names its sentence, its rank and the run that produced it (PROV-O), in a named graph of its own
([`mentions.py`](src/skillgraph/mentions.py)). A SHACL shape refuses any mention without provenance, and queries
over ESCO and O\*NET never see extracted facts unless they ask for that graph. Joining the two:

```
$ make mentions
338 sentences, 695 skill mentions, 4,154 quads
Skills these ads ask for most: Agile development 15, Java 14, work in teams 12, develop automated software tests 10 ...
ESCO occupations with the largest share of essential skills asked for in the ads:
   67%   6/9   ICT test analyst
   62%  10/16  user interface developer
   60%  12/20  web developer ...
```

## Questions in plain English: NL→SPARQL, measured

Ask *"Which courses teach a skill that Ada has?"* and get an answer from the graph,
with the query that produced it. [`nl2sparql.py`](src/skillgraph/nl2sparql.py) has the local LLM write SPARQL:

1. **Schema.** A summary of the classes and properties is generated from the ontology files, so it can't drift
   from the data.
2. **Entity lookup.** The LLM lists the names in the question, and each is matched to IRIs by exact label, then
   by embedding. The generator sees *"data scientist | ESCO occupation | &lt;…&gt;"* instead of guessing an IRI.
3. **Safe execution.** Queries run in a separate process with a 15-second timeout, read-only.
4. **One repair.** If the query fails to parse or returns nothing, the error goes back to the LLM once.

The baseline is **plain RAG**: the same LLM answers from the 8 most similar of 11,179 short text documents, one per
entity, written from the same graph ([`rag_baseline.py`](src/skillgraph/rag_baseline.py)).

**48 hand-written questions** with gold SPARQL ([`questions.yaml`](data/questions/questions.yaml)), 6 each of
lookups, joins, counts, negation, hierarchy, ESCO↔O\*NET crosswalk, O\*NET ratings and software. 16 are for
development and 32 are held out. A question counts as correct when the returned answers are exactly the gold set
(execution accuracy). F1 gives partial credit.

| System (32 held-out questions) | Exact | F1 |
|---|---|---|
| Plain RAG over entity documents | 9/32 (0.28) | 0.40 |
| **NL→SPARQL: schema + entity lookup + repair** | **21/32 (0.66)** | **0.71** |

On the dev questions: schema only 8/16, + entity lookup 12/16, + repair 12/16 (RAG: 7/16). Prompts were changed
using dev failures only ([`evaluate_qa.py`](src/skillgraph/evaluate_qa.py)).

**How stable is that?** The first measurement, before the Phase 11 ontology changes, was 18/32 (F1 0.68). Phase 11
changed the schema summary and every IRI in the prompt but no prompt wording, and the same pipeline scored 21/32:
joins, lookups and ratings went up, counts went down from 4/4 to 2/4. On 32 questions, a swing of three is what a
prompt change you didn't tune for can do, so read the gap to RAG (about 2×), not the exact score. One more caveat: a
prompt example (*Statisticians' level of Writing*) is close to test question R3 (*Statisticians' level of
Mathematics*), which SPARQL got right both times; without R3 it is 20/31.

**Where each one fails.** RAG got all 4 lookups right but no counts, ratings or joins: it can't count what it can't
see in 8 documents. SPARQL got 0 of 4 hierarchy questions in both runs. The model writes `sg:broaderSkill*` even
though the reasoner has already closed those links and the prompt says not to, and `*` also returns the starting
skill. Most other errors are wrong graph shapes (a property on the wrong node) rather than syntax errors.

## The ontology as a product

The schema is published, versioned and tested like code. **Reference page:**
[rithika-sr.github.io/skillgraph/ontology](https://rithika-sr.github.io/skillgraph/ontology/), and every term
IRI opens its own entry (try [`sg:SkillAssertion`](https://rithika-sr.github.io/skillgraph/ontology/#SkillAssertion)).

**How well, not just whether.** `sg:hasSkill` only says yes or no. A person's skill is now an `sg:SkillAssertion`
node: which skill, at which of four proficiency levels, on what evidence, from which source. The levels are a closed
SKOS scale (`owl:oneOf`, with an order you can compare). `sg:hasSkill` still works, because the reasoner derives it
through an OWL **property chain**:

```turtle
sg:hasSkill owl:propertyChainAxiom ( sg:hasSkillAssertion sg:assertedSkill ) .
```

```
$ make gap
  held          statistics  [Advanced]
  held          data mining  [Intermediate]
  held          SPARQL  [Novice]
```

**Where each fact comes from.** ESCO v1.1.0, O\*NET 31.1 and the sample profiles are each described once as a
DCAT dataset (publisher, version, landing page, licence where one is published), and every resource a loader writes
points at its dataset with `dcterms:source`. The ESCO–O\*NET crosswalk is a set of links, so it is described as a
VoID linkset: which datasets it connects and with which SKOS predicates. SHACL refuses any resource without exactly
one source.

**Requirements written as tests.** 12 [competency questions](ontology/competency_questions.yaml) ("Which of a
person's skills are held below Intermediate?", "Which dataset says this occupation requires this skill?") each have
a SPARQL query and an expected answer on a small fixture, run in CI. Ontology lint tests check that every term has a
label and a comment, that the data uses no undeclared `sg:` terms, that no axioms are added to terms owned by other
vocabularies, and that both ontologies carry a version IRI. The SPARQL-rule reasoner, now with property chains, is
still checked fact-for-fact against owlrl.

## What this project shows

| Topic | Where | In one line |
|---|---|---|
| **RDF modelling** | [`data/`](data/) | 515 hand-written triples: 52 skills, 10 roles, 26 courses, 6 fictional people, in Turtle |
| **Linked data** | [`data/skillgraph_extended.ttl`](data/skillgraph_extended.ttl) | 12 skills link to [ESCO](https://esco.ec.europa.eu/), the EU skills classification, with `skos:exactMatch` or `skos:closeMatch` |
| **SPARQL** | [`queries/`](queries/), [notebook 02](notebooks/02_sparql_queries.ipynb), the Explorer's console | Triple patterns, joins, `FILTER NOT EXISTS`, `OPTIONAL`, `GROUP BY`, `VALUES` |
| **OWL ontology + reasoning** | [`ontology/skillgraph.owl.ttl`](ontology/skillgraph.owl.ttl), [notebook 03](notebooks/03_owl_reasoning.ipynb) | A skill hierarchy, domain/range, transitive and inverse properties, a defined class, disjoint classes; 25% of the Explorer's edges are inferred |
| **SHACL validation** | [`ontology/skillgraph.shapes.ttl`](ontology/skillgraph.shapes.ttl), [notebook 04](notebooks/04_shacl_validation.ipynb) | Shapes with cardinality, class, datatype and SPARQL constraints, tested against [deliberately broken data](data/broken_examples.ttl) |
| **HermiT vs owlrl** | [notebook 05](notebooks/05_owlready2_reasoning.ipynb) | A tableau OWL 2 DL reasoner vs a rule-based OWL 2 RL one: same answers here, different behaviour on contradictions and "or" |
| **Open vs closed world** | notebooks 03–05, the Explorer's About tab | OWL infers from what's stated; SHACL and the gap analysis treat what's missing as missing |
| **A checked data pipeline** | [`src/export.py`](src/export.py) | Reason, then refuse to publish if the data is inconsistent, fails SHACL or has a prerequisite cycle |
| **Real data at scale** | [`src/skillgraph/`](src/skillgraph/) | ESCO + O\*NET + crosswalk, 287K triples; SPARQL-rule reasoning checked fact-for-fact against owlrl, about 100× faster |
| **LLM extraction + evaluation** | [`src/skillgraph/extraction.py`](src/skillgraph/extraction.py) | Local Qwen2.5-7B extracts and links skills to all 13,891 ESCO skills: RP@5 0.591 vs 0.464 for embeddings alone, on a held-out benchmark |
| **Provenance** | [`src/skillgraph/mentions.py`](src/skillgraph/mentions.py), [`to_rdf.py`](src/skillgraph/to_rdf.py) | Every source a DCAT dataset, the crosswalk a VoID linkset, extracted facts in a named graph with PROV-O; all checked by SHACL |
| **Ontology engineering** | [reference page](https://rithika-sr.github.io/skillgraph/ontology/), [`competency_questions.yaml`](ontology/competency_questions.yaml) | Proficiency as an n-ary relation with a property chain, a resolvable versioned namespace, 12 competency questions and lint rules run in CI |
| **Engineering** | [`Makefile`](Makefile), [`Dockerfile`](Dockerfile), [architecture](docs/ARCHITECTURE.md) | `make all` runs the whole build; the same build in a container; CI tests Python 3.9 and 3.12 and the container; every public function documented, enforced by lint |
| **Web app** | [`docs/index.html`](docs/index.html) | Vanilla JS, Cytoscape.js + fcose, Oxigraph (WebAssembly), light/dark, responsive; no build step, no server |

**Stack:** Python · [rdflib](https://rdflib.readthedocs.io/) · [owlrl](https://owl-rl.readthedocs.io/) ·
[owlready2](https://owlready2.readthedocs.io/) + HermiT · [pySHACL](https://github.com/RDFLib/pySHACL) ·
[pyvis](https://pyvis.readthedocs.io/) · [Cytoscape.js](https://js.cytoscape.org/) · [Oxigraph](https://github.com/oxigraph/oxigraph) ·
Playwright · Jupyter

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

**Rebuild the Explorer's data** after changing anything in `data/` or `ontology/`:

```bash
python src/export.py          # reason, check, and write docs/data/
```

**Test the Explorer** in headless Chromium:

```bash
pip install -r requirements-dev.txt && playwright install chromium   # once
python src/check_explorer.py                                         # against your local docs/
python src/check_explorer.py --live --media                          # against GitHub Pages, and refresh the screenshots and GIF
```

**The whole real-data build in one command:**

```bash
pip install -e ".[dev]"   # the package and test tools; no PyTorch, no Jupyter
make all                  # download, convert, SHACL gate, reason, consistency gate, gap analysis, ontology page
make help                 # every target, one line each
```

With the downloads already in place, `make all` takes about 20 seconds. Or in a container, with nothing installed
but Docker; downloads and outputs land in your `data/` and `docs/`:

```bash
make docker-all     # build the image, then make all inside it
make docker-test    # lint and tests inside the container
```

`docs/ARCHITECTURE.md` maps the modules, the data flow and where the checks are.

**Step by step** (about 45 MB into `data/raw/`, which git ignores: the 13 MB O\*NET zip, the 3 MB crosswalk and about 27 MB of cached ESCO API responses; the API needs no key):

```bash
make data        # ESCO slice from the API (cached), O*NET 31.1, the crosswalk
make build       # convert -> SHACL gate -> reason -> consistency gate
make gap         # the sample profile vs ESCO's data scientist
make benchmark   # SPARQL rules vs owlrl (owlrl takes about 1.5 minutes)
make test        # offline tests on synthetic fixtures; CI runs these
```

**Skill extraction** needs Ollama and the model (about 4.7 GB), once:

```bash
brew install ollama && ollama serve &     # or the installer from ollama.com
ollama pull qwen2.5:7b
make extract-eval   # validation split: all embedding variants, extract, rerank (about 8 minutes)
make extract-test   # the chosen setup on the test split (about 40 minutes)
make mentions       # write the extracted skills into a named graph and join them with ESCO
make qa-dev         # NL->SPARQL and plain RAG on the 16 dev questions (about 6 minutes)
make qa-test        # the held-out 32 (about 12 minutes)
make ask Q="Which courses teach a skill that Ada has?"
```

In Docker, the LLM targets need the larger image with PyTorch (CPU) and Ollama running on the host:

```bash
make docker-build-llm
docker run --rm -v "$PWD/data:/app/data" -e OLLAMA_HOST=http://host.docker.internal:11434 \
  skillgraph:llm make ask Q="Which essential skills does the ESCO occupation data analyst require?"
```

`make ontology-docs` regenerates the ontology reference page in `docs/ontology/` from the Turtle files.

LLM answers are cached in `data/build/llm_cache/`, so reruns are instant and give the same numbers.

To try the Explorer locally, serve the folder (it loads its data with `fetch`, which browsers block for `file://` pages):

```bash
python -m http.server --directory docs 8000
```

## Project layout

```
data/        RDF data (Turtle): the core teaching graph, the extended Explorer dataset, deliberately broken examples,
             and a synthetic sample profile (profiles/); downloads go to raw/ and build output to build/, both ignored
ontology/    OWL ontology (the schema) and SHACL shapes (the validation rules), each with a real-data extension,
             and the competency questions the ontology must answer
queries/     SPARQL queries (.rq), each with a comment explaining it; also the Explorer's example queries
notebooks/   One notebook per phase, with outputs saved
src/         export.py (data for the Explorer), check_explorer.py (browser tests + media),
             visualize.py and screenshot.py (the classic pyvis view)
src/skillgraph/  real data: download, to_rdf, pipeline (gates), reason (SPARQL rules), gaps, benchmark;
             extraction and its evaluation; nl2sparql, rag_baseline, evaluate_qa
data/questions/  48 questions with gold SPARQL for the NL->SPARQL evaluation
tests/       pytest, on synthetic fixtures (no network)
docs/        GitHub Pages: the Explorer (index.html), its data (data/), the classic view, screenshots,
             the ontology reference page (ontology/, generated by src/skillgraph/ontodoc.py),
             and ARCHITECTURE.md (how the code fits together)
Makefile     every step as a target; make all for the whole build, make help for the list
Dockerfile   the same build in a container (add --build-arg EXTRAS=dev,embeddings for the LLM targets)
```

## Roadmap

- [x] **Phase 1** — Repo setup + a hand-written Turtle file (30 triples)
- [x] **Phase 2** — Load and query the graph with rdflib + SPARQL
- [x] **Phase 3** — Define an ontology (classes, properties) with OWL and run a reasoner
- [x] **Phase 4** — Validate data with SHACL shapes
- [x] **Phase 5** — Reasoning with owlready2 and HermiT, plus disjointness
- [x] **Phase 6** — Interactive visualization with pyvis, and a recruiter-friendly README
- [x] **Phase 7** — The SkillGraph Explorer: a richer dataset with ESCO links, a checked export step, and a single-page app with gap analysis and in-browser SPARQL
- [x] **Phase 8** — Real data: ESCO + O\*NET + their crosswalk in Oxigraph, SPARQL-rule reasoning verified against owlrl, SHACL gates, tests and CI
- [x] **Phase 9** — LLM skill extraction linked to ESCO, scored on the TECH benchmark, written back with provenance
- [x] **Phase 10** — Questions in plain English: NL→SPARQL with entity lookup and repair, scored by execution accuracy against plain RAG
- [x] **Phase 11** — Ontology engineering: proficiency levels with a property chain, DCAT/VoID provenance for every source, a resolvable versioned namespace, competency questions and lint rules as tests
- [x] **Phase 12** — Engineering polish: one command for the whole build, a container, CI on two Python versions and in the container, documented code
- [ ] **Next** — presentation: a shorter README, with these phase notes on their own page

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
- A **URI** like `sg:Python` (short for `<https://rithika-sr.github.io/skillgraph/ontology#Python>`) is a globally unique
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

### Phase 7 — The SkillGraph Explorer

[`data/skillgraph_extended.ttl`](data/skillgraph_extended.ttl) adds 52 skills, 10 roles, 26 courses and 6 people on top of the
untouched core file. [`src/export.py`](src/export.py) reasons over everything and writes the browser's data.
[`docs/index.html`](docs/index.html) is the Explorer, and [`src/check_explorer.py`](src/check_explorer.py) tests it in headless Chromium.

**Let the reasoner do the typing.** Each new skill is typed with only its most specific class (PyTorch is a
`DeepLearningSkill`). `DeepLearningSkill ⊑ MachineLearningSkill ⊑ Skill` does the rest: the Explorer shows 66 inferred types.
Prerequisites are written only between direct neighbours, and transitivity adds 74 more links.

**Linked data means reusing identifiers, carefully.** Twelve skills point at ESCO URIs, all looked up in the ESCO API.
I used `skos:exactMatch` only where ESCO's concept means the same thing, and `skos:closeMatch` where it's near
("utilise machine learning" vs my "Machine learning"). The lookup also caught a trap: ESCO's "SPARK" is a Java web
framework, not Apache Spark, so it isn't linked. The SKOS properties are declared as annotation properties, which keeps
the ontology in OWL 2 DL.

**Make the pipeline refuse bad data.** `export.py` applies Phase 4 and 5's lessons as gates: it stops if owlrl finds a
contradiction, if SHACL fails, or if a prerequisite chain loops back on itself. A cycle would show up as a skill that is
its own prerequisite once transitivity runs. Notebooks 04 and 05 now also check the full dataset, and HermiT agrees it's consistent.

**Gap analysis is graph algorithms on top of semantics.** Missing skills are a closed-world set difference.
Prerequisites come from the reasoner's transitive closure. The learning path is a topological sort (Kahn's algorithm) over
written prerequisite links, ties broken alphabetically. Course recommendations are a greedy set cover. The check script
recomputes each gap with an independent SPARQL query and verifies that every prerequisite comes before the skill it unlocks.

**SPARQL in the browser.** Oxigraph compiled to WebAssembly loads the exported Turtle (876 triples, OWL bookkeeping removed)
and runs the repo's own `.rq` files, the same queries as notebook 02. On the bigger dataset Query 2's `OPTIONAL` finally
matters: AI Engineer has no holder, and the row stays with an empty column instead of disappearing.

**Design decisions for a readable graph:**
- *Hue is for skill areas only.* With 11 categories, a colour-blind-safe palette (8 hues, validated in light and dark mode)
  can't cover them all. So the 8 skill areas get the hues, deep learning and LLM skills share their parent's machine-learning
  colour, and people, roles and courses get neutral tones with their own shapes.
- *Semantic zoom.* People and roles are labelled at the overview zoom. Skill and course labels appear as you zoom in, and hovering any node shows its name.
- *A task-specific layout for the task view.* The overview uses fcose, seeded so it's identical on every load and laid out
  on written edges only, so toggling inferred facts never moves a node. Gap analysis hides everything else and lays the
  relevant nodes out top to bottom in prerequisite order, with held skills on the left and courses on the right.
- *Meaning without colour.* In the gap view, borders carry the meaning (dashed = missing and required, dotted = missing
  prerequisite, solid = already held), steps are numbered, and the side panel repeats everything as text.
- *Edge labels only on hover or selection*, and node size by number of hand-written connections.

**Test the real thing.** The check script runs the same assertions against a local copy (served through Playwright,
no server needed) and the live GitHub Pages URL: all nodes render, the gaps match SPARQL, the console runs queries in
Oxigraph, dark mode and a 390px mobile layout work, and there are no console errors.

### Phase 8 — Real data: ESCO and O\*NET

[`src/skillgraph/`](src/skillgraph/) downloads three official sources, converts them with the same ontology
([`skillgraph_real.owl.ttl`](ontology/skillgraph_real.owl.ttl) adds what they need), validates, reasons and answers
gap questions. Raw files are never committed: `make data` fetches them, and every ESCO API response is cached.
The API returns some lists in a different order on each call, so the loader sorts them: two independent fetches
produce byte-identical slices.

**Keep the official identifiers.** ESCO URIs are used as published, so anyone can look up `esco:…/skill/ccd0a1d9…` and
get "Python (computer programming)". O\*NET has no URIs, so its occupations and skills use their O\*NET OnLine pages.
Only things with no identifier anywhere (software products, ratings) get one from this project.

**Ratings need an n-ary relation.** "Data Scientists need Mathematics at importance 4.38, level 5.0" has three parts,
and a triple has two ends. Each rating becomes its own node (`sg:SkillRating`) with `ratedFor`, `ratedSkill`,
`importance` and `level`. Rows O\*NET marks "recommend suppress" (too few or unreliable responses) are skipped.

**The crosswalk has a direction.** In a row like *Transportation Managers · broadMatch · import export manager in
household goods*, the O\*NET occupation is the broader one. Reading a few rows of each kind settled that before
writing any triples.

**SHACL earned its place on day one.** On the first full build it found two real bugs:
- "C", "C++" and "C#" all became `software/c`, so one node had three labels (`sh:maxCount 1` on `rdfs:label`).
  Identifiers now spell out `+` and `#`, and the loader raises if two names ever share one.
- 10 specialised ESCO occupations have no ISCO group, because they sit under a broader occupation instead. That's
  ESCO's design, not bad data, so the shape now uses `sh:or`: an ISCO group *or* a broader occupation.

**Reason with the rules you use.** owlrl applies all of OWL 2 RL to every triple: 0.3 s on the hand-written graph,
81 s and about 0.5 GB on the real one. The ontology only uses six kinds of rule (subclass, sub-property,
domain/range, inverse, transitive, one defined-class pattern), so [`reason.py`](src/skillgraph/reason.py) runs those as
SPARQL updates in Oxigraph until a round adds nothing: 0.62 s (on the Phase 8 graph). The speed only counts if the answers match, so
[`benchmark.py`](src/skillgraph/benchmark.py) compares the facts both produce about individuals (types and links),
leaving out OWL bookkeeping like `owl:sameAs x x` that nothing queries. They are identical on both graphs (590 and
168,290 facts), and a test keeps it that way. The trade-off: add an OWL feature to the ontology and you must add its rule
(Phase 11 did exactly that, for property chains).

**Hierarchies change what "has the skill" means.** A strict gap says the profile lacks *query languages*. With
ESCO's hierarchy and a transitive `broaderSkill`, SPARQL covers it. The report shows "held", "via narrower" and
"missing" separately, so the reader can decide how much a narrower skill should count.

**What real data doesn't have.** ESCO and O\*NET have no prerequisite links, so the topologically sorted learning path
from Phase 7 still runs only on the hand-written graph. On real data, missing skills are ranked by essential vs optional,
by how many occupations need them, and by O\*NET importance.

### Phase 9 — Extracting skills with an LLM, and measuring it

[`extraction.py`](src/skillgraph/extraction.py) finds the ESCO skills in a job-ad sentence three ways, and
[`evaluate_extraction.py`](src/skillgraph/evaluate_extraction.py) scores them on TECH.

**Decide on validation, report on test.** The validation split has 75 labelled sentences, test has 338. Every choice
below was made on validation, and the test split was run once. Test scores came out lower for every method
(embeddings: RP@5 0.635 on validation, 0.464 on test), which is why the README only quotes test numbers.

**Linking is retrieval.** "Link to ESCO" means ranking 13,891 skills. Embedding the sentence and comparing it to
ESCO labels is the baseline. Two findings from validation:
- bge-base beat MiniLM (RP@5 0.635 vs 0.530).
- Adding ESCO's descriptions to the labels made both worse (0.503 for bge). Descriptions are long and generic
  ("the ability to…"), so they pull every skill towards the same region of the embedding space.

**The LLM does two jobs.** First it lists the skill phrases in a sentence ("PostgreSQL", "work in a team"). Each
phrase is retrieved separately, which helps sentences that ask for several things. Then it sees the top 20 ESCO
candidates with a one-line description and picks the ones the sentence really asks for.

**Let each part do what it's good at.** With the LLM's own ordering, the reranker improved RP@5 but lowered RP@1
(0.467 vs 0.587 for extraction alone, on validation). It picked the right set, but put a weaker match first. Keeping
its choices in retrieval order gave the best of both (RP@1 0.587, RP@5 0.692 on validation): the LLM decides
*which*, similarity decides *order*.

**Know where the errors are.** On test, the misses split almost evenly: 179 were never retrieved and 162 were
retrieved but not chosen. So a better retriever (or more candidates) and a better chooser would each help. The
exact-label metric is strict: ESCO has many near-duplicates (*collaborate with engineers*, *liaise with engineers*),
and a defensible neighbour scores zero.

**Reproducible LLM runs.** Temperature 0, a fixed seed, and a disk cache keyed by model and prompt. Rerunning the
evaluation makes no LLM calls and gives identical numbers. Changing a prompt changes the key, so old answers can't
leak into a new experiment.

**Extracted is not the same as published.** An LLM's output is a claim, not a fact. Mentions live in a named graph
per run, each one says which run made it (PROV-O `wasGeneratedBy`), and SHACL rejects any mention without that link.
ESCO and O\*NET stay in the default graph, so every query chooses whether to see extracted facts.

**The hierarchy matters again.** Ranking occupations by "essential skills the ads ask for" first put *numerical tool
and process control programmer* on top, because ESCO lists 35 programming languages as its essential skills one by
one, while *software developer* just says "computer programming". Counting a mention through `broaderSkill` (Java
→ computer programming) and ranking by share fixed it: test analysts, UI and web developers, database designers.

### Phase 10 — Asking the graph in plain English

[`nl2sparql.py`](src/skillgraph/nl2sparql.py) turns a question into SPARQL, and
[`evaluate_qa.py`](src/skillgraph/evaluate_qa.py) checks the answers against 48 hand-written gold queries.

**Score the answers, not the query.** Two different queries can both be right, so a question counts as correct
when its results match the gold results (execution accuracy). If the generated query returns several columns, the
column closest to the gold answers is scored, with IRIs replaced by their labels.

**IRIs are where it breaks.** With only the schema, the model invents IRIs like `sg:Kafka` or matches labels with
the wrong case. Looking the names up first and listing the candidates (label, kind, IRI) fixed most of that.
Names are shared across sources: "Python" is a hand-written skill, an ESCO skill and O\*NET software, so the
listing says which is which.

**Repair needs to be told to change something.** The first repair prompt often got the same broken query back.
Asking it to find the cause and write a *different* query made repair useful (dev: 10/16 → 12/16 at the time;
after the Phase 11 schema change, entity lookup alone reached 12/16 and repair added nothing).

**The reasoner and the model disagree.** Transitive links like `broaderSkill` are already materialized, so a
plain triple pattern returns every ancestor. The model still writes `broaderSkill*` from habit, which adds the
skill itself. A rule in the prompt didn't stop it: hierarchy was 0 of 4 on test. The fix would belong in the
system (rewrite `*` paths on closed properties) rather than in more prompt text.

**RAG is fine at lookups, bad at structure.** Plain RAG answered every "what is X's …" question, but no counts and
no ratings. Questions about *how many*, *which don't*, or *rated above* need the whole graph, not 8 documents.

**Keep the test set clean, and check that you did.** The test split ran once at the end. Checking afterwards, I
found one prompt example almost repeats a test question (same occupation and rating, another skill), so the README
gives the score with and without it. Examples should be written after the questions and checked against them. 16 dev questions are noisy: hierarchy
went from 2/2 to 0/2 between two prompt versions, which is why I stopped tuning instead of chasing dev.

### Phase 11 — Engineering the ontology

**Requirements as tests.** Two questions had no answer before this phase: "How well does Pat know statistics?" and
"Which source says that?". Those, and ten about what the ontology already covered, are now competency questions,
each with a SPARQL query and an expected result on a small fixture, so the ontology has acceptance tests. CQ12 ("which occupations need a skill I only hold at Novice?") uses proficiency, the hierarchy and
occupations together, which is the kind of question the extra structure is for.

**N-ary relations again.** A property can't carry a level: `Pat hasSkill Statistics` has nowhere to put
"Advanced". The usual fix is the one O\*NET ratings already use: make the relationship a node. The cost is that
every query about skills gets longer, and old queries break. An OWL property chain fixes the second problem:
`hasSkillAssertion ∘ assertedSkill ⊑ hasSkill`, so every assertion still produces a plain `hasSkill` link. The
NL→SPARQL gold queries and the gap analysis kept working without a change.

**A closed scale.** The four levels are an `owl:oneOf` enumeration plus `owl:AllDifferent`, so "Guru" is not a
level, and no two levels are the same thing. OWL alone wouldn't reject `sg:proficiency sg:Guru`, though: under the
open world it would just infer that Guru is one of the four. SHACL's `sh:in` is what rejects it. Same lesson as
Phase 4: OWL infers, SHACL checks.

**Provenance at the right grain.** Named graphs per source would be the most precise, but the extracted mentions
already use named graphs to stay *out* of default queries, and a union default graph would undo that. Each
resource comes from exactly one source here (ESCO URIs only from ESCO, ratings only from O\*NET), so a
`dcterms:source` per resource answers "who says so?" for every fact except the crosswalk links. Those are described
as a VoID linkset, whose link predicates say which triples it contributes.

**Don't edit other people's vocabularies.** My first version gave `dcterms:source` a range of `dcat:Dataset`. That
quietly changes what `dcterms:source` means for anyone who loads this ontology (Hogan calls it ontology hijacking).
Now external terms are only declared, never given axioms, and a test fails if one is.

**A namespace that resolves.** `example.org` IRIs can't be looked up. The terms now live under
`https://rithika-sr.github.io/skillgraph/ontology#`, which GitHub Pages serves from `docs/`: the generated reference
page has an anchor per term, and the Turtle sits next to it, with a frozen copy at the version IRI. Pages can't do
content negotiation, so a client asking for Turtle at a term IRI still gets HTML; the page links to the files.

**Lint finds what review misses.** The "every term has a comment" test failed on its first run: three Phase 9
properties had labels and no comments.

### Phase 12 — Making it easy to run

**One command, and the same command in a container.** `make all` chains the steps that were already targets.
The container runs that same Makefile, so there is one definition of the build, not two. Mounting `data/` keeps the
downloads and the LLM cache on the host, so a container rebuild doesn't start from zero.

**Two images, not one.** Building, validating, reasoning and the gap analysis need no PyTorch; the image for them
is about 450 MB. The LLM targets also embed text, and with PyTorch (CPU only) the image is about 2.1 GB. Making
everyone pull the large one to run the tests would be the wrong default.

**Claims you can check.** `pyproject.toml` said `requires-python >= 3.9` but nothing ran on 3.9; CI now does,
through uv, since GitHub's runners no longer offer 3.9. It
also said the licence was MIT, which I had added myself and which nothing else in the repository says, so I
removed it. The dependency list now lives in `pyproject.toml`, and CI installs from it, so the list is tested too.

**Small things containers expose.** The Ollama address was hard-coded to `127.0.0.1`, which inside a container is
the container itself. It now reads `OLLAMA_HOST`, Ollama's own variable, in any of the forms Ollama accepts.
