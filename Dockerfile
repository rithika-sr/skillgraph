# SkillGraph: build, validate and query the skills graph in a clean environment.
#
#   docker build -t skillgraph .
#   docker run --rm -v "$PWD/data:/app/data" -v "$PWD/docs:/app/docs" skillgraph make all
#   docker run --rm skillgraph make check
#
# The default image leaves out PyTorch and Jupyter: enough to build, validate,
# reason, run the gap analysis and the tests. The LLM targets (ask, qa-*,
# extract-*, mentions) also embed text; build them in with
#   docker build --build-arg EXTRAS=dev,embeddings -t skillgraph:llm .
# and run Ollama on the host:
#   docker run --rm -v "$PWD/data:/app/data" \
#     -e OLLAMA_HOST=http://host.docker.internal:11434 skillgraph:llm make ask Q="..."
FROM python:3.11-slim

ARG EXTRAS=dev
# CPU-only PyTorch when EXTRAS includes embeddings; ignored otherwise.
ENV PIP_EXTRA_INDEX_URL=https://download.pytorch.org/whl/cpu

RUN apt-get update \
    && apt-get install -y --no-install-recommends make \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home app
WORKDIR /app

# Dependencies first, so editing code does not reinstall them.
COPY pyproject.toml README.md ./
RUN mkdir -p src/skillgraph && touch src/skillgraph/__init__.py \
    && pip install --no-cache-dir ".[$EXTRAS]" \
    && pip uninstall -y skillgraph

COPY --chown=app:app . .
RUN pip install --no-cache-dir --no-deps -e . && chown app:app /app

USER app
# The embedding model downloads once into the mounted data folder.
ENV PY=python PYTHONUNBUFFERED=1 HF_HOME=/app/data/build/hf
CMD ["make", "help"]
