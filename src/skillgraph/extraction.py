"""Find the ESCO skills a job-ad sentence asks for.

Three methods, each returning a ranked list of ESCO skill indices per sentence:

  embed      embed the whole sentence, rank ESCO skills by cosine similarity
  extract    an LLM lists the skill phrases in the sentence; each phrase is
             embedded and matched to ESCO; candidates are merged by best score
  rerank     extract, then the LLM picks which of the top candidates the sentence
             really asks for; those come first, in retrieval order, then the rest

The LLM runs locally through Ollama (no API key, no cost). Every response is
cached on disk, keyed by model and prompt, so a rerun gives the same output.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from pathlib import Path

from .config import BUILD
from .skill_index import SkillIndex

OLLAMA = "http://127.0.0.1:11434/api/chat"
LLM_CACHE = BUILD / "llm_cache"

EXTRACT_PROMPT = """You read sentences from job ads and list the skills, knowledge and competences a candidate needs.

Rules:
- Use short phrases (1-6 words), close to the sentence's own words.
- Include tools, languages and technologies (e.g. "PostgreSQL", "Python").
- Include soft skills only when the sentence asks for them (e.g. "work in a team").
- Leave out job titles, company facts, benefits and years of experience.
- If the sentence asks for nothing, return an empty list.

Answer in JSON: {{"skills": ["...", "..."]}}

Sentence: {sentence}"""

RERANK_PROMPT = """A job ad contains this sentence:

"{sentence}"

Below are candidate skills from ESCO, the European skills classification.
Choose the ones this sentence asks a candidate to have. Most sentences need 1-3.
Order them from best to worst match. If none fit, return an empty list.

{candidates}

Answer in JSON with the candidate numbers: {{"selected": [3, 1]}}"""


class Ollama:
    def __init__(self, model: str = "qwen2.5:7b", cache_dir: Path = LLM_CACHE):
        self.model = model
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.calls = 0

    def json(self, prompt: str) -> dict:
        key = hashlib.sha1(f"{self.model}\n{prompt}".encode()).hexdigest()
        cached = self.cache_dir / f"{key}.json"
        if cached.exists():
            return json.loads(cached.read_text())
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0, "seed": 7},
        }
        req = urllib.request.Request(
            OLLAMA, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            content = json.load(resp)["message"]["content"]
        self.calls += 1
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = {}  # a malformed answer counts as "found nothing"
        cached.write_text(json.dumps(data))
        return data


def embed_rank(index: SkillIndex, sentences: list[str], k: int = 100) -> list[list[int]]:
    return [[i for i, _ in hits] for hits in index.search(sentences, k)]


def extract_phrases(llm: Ollama, sentence: str) -> list[str]:
    skills = llm.json(EXTRACT_PROMPT.format(sentence=sentence)).get("skills", [])
    return [s.strip() for s in skills if isinstance(s, str) and s.strip()][:10]


def candidates(
    index: SkillIndex, sentence: str, phrases: list[str], per_phrase: int = 10, k: int = 100
) -> list[tuple[int, float]]:
    """ESCO candidates for a sentence: each phrase's top hits first, then the sentence's own.

    A skill found by several queries keeps its best score. The sentence's hits
    are included so a missed phrase can still be recovered by the reranker and
    so every method returns a full ranking for MRR.
    """
    best: dict[int, float] = {}
    if phrases:
        for hits in index.search(phrases, per_phrase):
            for i, score in hits:
                best[i] = max(best.get(i, -1.0), score + 1.0)  # +1: phrase hits rank above sentence hits
    for i, score in index.search([sentence], k)[0]:
        best.setdefault(i, score)
    return sorted(best.items(), key=lambda kv: -kv[1])


def extract_rank(index: SkillIndex, llm: Ollama, sentence: str) -> list[int]:
    return [i for i, _ in candidates(index, sentence, extract_phrases(llm, sentence))]


def rerank_rank(
    index: SkillIndex, llm: Ollama, sentence: str, shortlist: int = 20
) -> tuple[list[int], list[int]]:
    """Returns (full ranking, the skills the LLM chose)."""
    ranked = [i for i, _ in candidates(index, sentence, extract_phrases(llm, sentence))]
    short = ranked[:shortlist]
    lines = []
    for n, i in enumerate(short, 1):
        desc = index.skills[i]["description"].split(". ")[0][:140]
        lines.append(f"{n}. {index.labels[i]}: {desc}")
    answer = llm.json(RERANK_PROMPT.format(sentence=sentence, candidates="\n".join(lines)))
    chosen = []
    for n in answer.get("selected", []):
        if isinstance(n, int) and 1 <= n <= len(short) and short[n - 1] not in chosen:
            chosen.append(short[n - 1])
    # The LLM decides WHICH skills apply; retrieval decides their ORDER. On the
    # validation split, keeping the LLM's own order gave RP@1 0.467 against
    # 0.587 for retrieval order, with the same chosen set.
    picked = set(chosen)
    chosen = [i for i in ranked if i in picked]
    return chosen + [i for i in ranked if i not in picked], chosen
