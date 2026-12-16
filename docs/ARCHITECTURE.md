# How SkillGraph fits together

This page maps the code in `src/skillgraph/`: what each module does, how data moves through
the system, and where the checks are. For results and the reasons behind them, see the
[README](../README.md). For the vocabulary, see the
[ontology reference](https://rithika-sr.github.io/skillgraph/ontology/).

## Data flow

```mermaid
flowchart LR
    subgraph sources["Downloads (data/raw/, not in git)"]
        ESCO["ESCO REST API<br/>slice, cached per response"]
        ONET["O*NET 31.1<br/>text files"]
        XW["ESCO to O*NET<br/>crosswalk CSV"]
        TECH["TECH benchmark<br/>job-ad sentences"]
    end

    subgraph build["make build (pipeline.py)"]
        RDF["to_rdf<br/>records to RDF"]
        SHACL{"SHACL gate<br/>must conform"}
        REASON["reason<br/>SPARQL rules in Oxigraph"]
        CONS{"consistency gate<br/>no disjoint clash"}
    end

    ESCO --> RDF
    ONET --> RDF
    XW --> RDF
    RDF --> SHACL --> REASON --> CONS
    CURATED["ontology/ + data/<br/>ontologies, curated graph,<br/>profiles"] --> REASON

    CONS --> GAPS["gaps<br/>skill-gap queries"]
    CONS --> NL["nl2sparql<br/>question to SPARQL"]
    CONS --> RAG["rag_baseline<br/>plain RAG to compare"]
    TECH --> EXT["extraction<br/>embed, extract, rerank"]
    EXT --> MENT["mentions<br/>named graph of extracted skills"]
    MENT --> CONS
    LLM(["Ollama<br/>qwen2.5:7b, local"]) -.-> NL
    LLM -.-> RAG
    LLM -.-> EXT
```

The build stops at either gate: data that breaks a SHACL shape, or a graph that puts one
individual in two disjoint classes, never reaches the queries.

## Modules

| Module | What it does | Reads | Writes |
|---|---|---|---|
| `config` | Paths, the ESCO slice (ISCO groups), source URLs | | |
| `download` | Fetches every source; skips files already present | the web | `data/raw/` |
| `esco` | Walks the ESCO API from ISCO groups to occupations, skills and broader skills | ESCO API | `data/raw/esco/` (the slice, plus a cache of every response) |
| `to_rdf` | Turns parsed records into RDF, each resource linked to its source dataset | `data/raw/` | `data/build/real.nt` |
| `pipeline` | Convert, validate, reason, check consistency; stops on failure | the above, `ontology/`, `data/` | `data/build/stats.json` |
| `reason` | Loads Turtle and N-Triples into Oxigraph; runs only the OWL rules the ontology uses, as SPARQL updates, until nothing new appears | an Oxigraph store | the same store |
| `benchmark` | Compares `reason` with owlrl: same facts, and how long each takes | both graphs | `data/build/benchmark.json` |
| `gaps` | Skill gaps: held, held via a narrower skill, missing; closest occupations; O*NET ratings and software | the reasoned store | stdout |
| `skill_index` | Embeds every ESCO skill once; nearest skills by cosine similarity; loads TECH | ESCO skills | `data/build/embeddings/` |
| `extraction` | Three ways to find the ESCO skills a sentence asks for; the Ollama client with its disk cache | `skill_index`, Ollama | `data/build/llm_cache/` |
| `evaluate_extraction` | Scores extraction on TECH (validation for choosing, test once) | TECH | `data/build/extraction_*.json` |
| `error_analysis` | Sorts extraction misses into "not retrieved", "not selected", "not in ESCO" | extraction output | `data/build/errors_*.json` |
| `mentions` | Writes extracted skills into their own named graph, marked as extracted | TECH test, extractor | `data/build/mentions.nq` |
| `nl2sparql` | Plain-English question to SPARQL: link entities, generate, run read-only, repair once | the reasoned store, Ollama | stdout |
| `rag_baseline` | The same questions answered by retrieving text built from the graph | the reasoned store, Ollama | `data/build/embeddings/` |
| `evaluate_qa` | Execution accuracy and F1 for both, dev split for choices, test split once | `data/questions/` | `data/build/qa_*.json` |
| `ontodoc` | The ontology reference page and the published Turtle copies | `ontology/` | `docs/ontology/`, `docs/shapes/` |

## Checks

- **Build gates.** `pipeline` validates the real data and every profile against
  `ontology/skillgraph_real.shapes.ttl`, then checks consistency after reasoning.
- **Tests** (`make test`, offline, about one second). They run on small synthetic fixtures and the
  hand-written graph, never the downloads:
  - the SPARQL rules derive the same facts as owlrl;
  - each SHACL shape accepts good data and rejects a matching bad case;
  - the 12 competency questions in `ontology/competency_questions.yaml` return their expected
    answers;
  - every term is labelled and documented, data uses only declared terms, and no axioms are
    added to other vocabularies;
  - the published copies in `docs/ontology/` match the sources.
- **Lint** (`make lint`): ruff, including a rule that every public module, class and function
  has a docstring.
- **CI** runs lint and tests on Python 3.9 and 3.12, and builds the container and runs the tests
  inside it.

## Design choices

- **SPARQL rules instead of a general OWL reasoner on the real graph.** owlrl applies every
  OWL 2 RL rule to every triple. `reason` runs only the rules this ontology uses, inside the
  triple store. A test and `make benchmark` check that both give the same facts.
- **Oxigraph for the real graph, rdflib for the small one.** The real graph has about 290K
  triples before reasoning; Oxigraph loads and queries it in memory, and the rules run as SPARQL updates.
  rdflib and pySHACL handle parsing and validation.
- **Downloads cached on disk.** Every ESCO API response is saved, so a rebuild makes no requests
  and gives the same graph.
- **LLM answers cached by prompt.** The Ollama client keys its cache on the model and the full
  prompt. Re-running an evaluation costs nothing; changing any prompt text means new calls.
  That is why prompt strings are left alone unless a change is intended.
- **Choose on dev, report on test once.** Extraction and question answering each have a split
  for comparing variants and a held-out split that is run once with the chosen setup (`--final`).

## Running it

```bash
make all        # download, build, gap analysis, ontology page
make check      # lint and tests
make docker-all # the same build in a container; outputs land in ./data and ./docs
```

`make help` lists every target. The LLM targets need [Ollama](https://ollama.com) with
`qwen2.5:7b`. In Docker, use the `skillgraph:llm` image (`make docker-build-llm`) and set
`OLLAMA_HOST=http://host.docker.internal:11434`.
