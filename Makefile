PY ?= python

.PHONY: setup data build gap benchmark extract-eval extract-test mentions qa-dev qa-test ask ontology-docs test lint

setup:            ## install everything, including Jupyter and the notebook extras
	$(PY) -m pip install -r requirements.txt -r requirements-ci.txt

data:             ## download ESCO (API slice), O*NET 31.1 and the ESCO-O*NET crosswalk into data/raw/
	cd src && $(PY) -m skillgraph.download

build:            ## convert, validate with SHACL, reason, check consistency
	cd src && $(PY) -m skillgraph.pipeline

gap:              ## the sample analyst vs ESCO's data scientist, plus the closest occupations
	cd src && $(PY) -m skillgraph.gaps --person sample-analyst --occupation "data scientist" --nearest

benchmark:        ## SPARQL rules vs owlrl on both graphs (owlrl takes about 1.5 minutes on the real one)
	cd src && $(PY) -m skillgraph.benchmark --real

extract-eval:     ## score skill extraction on TECH validation (needs Ollama running with qwen2.5:7b)
	cd src && $(PY) -m skillgraph.evaluate_extraction --split validation --llm

extract-test:     ## the setup chosen on validation, on the TECH test split
	cd src && $(PY) -m skillgraph.evaluate_extraction --split test --llm --final

mentions:         ## write extracted skills into a named graph and join them with ESCO
	cd src && $(PY) -m skillgraph.mentions --demand

qa-dev:           ## NL->SPARQL and plain RAG on the 16 dev questions (needs Ollama with qwen2.5:7b)
	cd src && $(PY) -m skillgraph.evaluate_qa --split dev

qa-test:          ## the same on the 32 held-out test questions
	cd src && $(PY) -m skillgraph.evaluate_qa --split test --final

ask:              ## ask one question, e.g. make ask Q="Which skills does a data scientist need?"
	cd src && $(PY) -m skillgraph.nl2sparql "$(Q)"

ontology-docs:    ## regenerate the ontology reference page and Turtle copies in docs/ontology/
	cd src && $(PY) -m skillgraph.ontodoc

test:
	$(PY) -m pytest -q

lint:
	ruff check src/skillgraph tests && ruff format --check src/skillgraph tests
