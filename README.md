# SkillGraph

**A skills knowledge graph built from two official classifications, ESCO and O\*NET.** It has a published,
versioned ontology, SHACL quality gates on every build, fast rule-based reasoning, LLM skill extraction from job ads
and plain-English questions answered with SPARQL. Every result below is measured, with the method beside it.

**[▶ Open the Explorer](https://rithika-sr.github.io/skillgraph/)** ·
[ontology reference](https://rithika-sr.github.io/skillgraph/ontology/) ·
[how the code fits together](docs/ARCHITECTURE.md) ·
[what I learned, phase by phase](docs/LEARNING.md)

[![Gap analysis in the SkillGraph Explorer: choosing a person and a target role highlights the missing skills, a learning path in prerequisite order, and courses](docs/demo.gif)](https://rithika-sr.github.io/skillgraph/)

## Results at a glance

| | Result | Details |
|---|---|---|
| **Real data** | 287K triples from ESCO, O\*NET 31.1 and their crosswalk; SHACL validates every build | [below](#on-real-data-esco--onet) |
| **Reasoning** | Targeted SPARQL rules in Oxigraph: **1.3 s** vs 136.6 s for owlrl, the same 168,294 facts | [below](#on-real-data-esco--onet) |
| **Skill extraction** | Local Qwen2.5-7B links job-ad sentences to 13,891 ESCO skills: **RP@5 0.591** vs 0.464 for embeddings alone (TECH test, 338 sentences) | [below](#skills-from-job-ads-llm-extraction-measured) |
| **Plain-English questions** | NL→SPARQL **21/32** exactly right vs 9/32 for plain RAG on held-out questions | [below](#questions-in-plain-english-nlsparql-measured) |
| **Ontology** | Resolvable, versioned namespace; proficiency and provenance modelled; 12 competency questions run as tests | [below](#the-ontology-as-a-product) |
| **Engineering** | `make all` builds everything (about 20 s once downloaded); Docker image; 134 offline tests; CI on Python 3.9 and 3.12 and in the container | [how to run](#how-to-run) |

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
| SHACL validation of all 287K triples | 11.5 s, conforms (it caught two real modelling bugs first; see [Phase 8](docs/LEARNING.md#phase-8--real-data-esco-and-onet)) |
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

## Try it: the SkillGraph Explorer

The browser app runs on the hand-written teaching graph (515 triples: 52 skills, 10 roles, 26 courses and 6 fictional
people), with the same OWL reasoning and SHACL checks. No server: the graph and a SPARQL engine run in the page.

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

## What I learned

Notes from each of the twelve phases, from the first Turtle file to the container, are in
[docs/LEARNING.md](docs/LEARNING.md).
