PY ?= python
IMAGE ?= skillgraph

.DEFAULT_GOAL := help
.PHONY: help all install setup data build gap benchmark extract-eval extract-test mentions qa-dev qa-test ask \
	ontology-docs test lint check docker-build docker-build-llm docker-all docker-test

help:             ## list the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:[^#]*## /\t/' | awk -F'\t' '{printf "  %-14s %s\n", $$1, $$2}'

all: data build gap ontology-docs  ## download, build, validate, reason, run the gap analysis, regenerate the ontology page

install:          ## the package and the test tools (no PyTorch, no Jupyter)
	$(PY) -m pip install -e ".[dev]"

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

ask:              ## ask one question, e.g. make ask Q="Which essential skills does the ESCO occupation data analyst require?"
	cd src && $(PY) -m skillgraph.nl2sparql "$(Q)"

ontology-docs:    ## regenerate the ontology reference page and Turtle copies in docs/ontology/
	cd src && $(PY) -m skillgraph.ontodoc

test:             ## the offline test suite (synthetic fixtures, no downloads, no LLM)
	$(PY) -m pytest -q

lint:             ## ruff: lint and formatting
	ruff check src/skillgraph tests && ruff format --check src/skillgraph tests

check: lint test  ## what CI runs

docker-build:     ## build the container image
	docker build -t $(IMAGE) .

docker-all: docker-build  ## make all inside the container; downloads and outputs land in ./data
	docker run --rm --user "$$(id -u):$$(id -g)" -v "$(CURDIR)/data:/app/data" -v "$(CURDIR)/docs:/app/docs" $(IMAGE) make all

docker-build-llm: ## the image with PyTorch (CPU) for the LLM targets
	docker build --build-arg EXTRAS=dev,embeddings -t $(IMAGE):llm .

docker-test: docker-build  ## the test suite inside the container
	docker run --rm $(IMAGE) make check
