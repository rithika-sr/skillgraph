PY ?= python

.PHONY: setup data build gap benchmark test lint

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

test:
	$(PY) -m pytest -q

lint:
	ruff check src/skillgraph tests && ruff format --check src/skillgraph tests
