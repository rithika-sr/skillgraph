"""Baseline: answer the same questions with plain RAG over text built from the graph.

Every entity gets one short document written from the reasoned graph (so it
holds the same facts SPARQL can see, inferred links included). A question
retrieves the 8 closest documents by embedding, and the LLM answers from them.
This is what "just put the knowledge in a vector store" looks like, scored
the same way as NL-to-SPARQL.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict

import numpy as np

from .config import BUILD
from .extraction import Ollama
from .nl2sparql import PREFIX_BLOCK

MAX_LIST = 60  # names per list in a document; longer lists are cut and say how many there were


def _fmt(names, limit: int = MAX_LIST) -> str:
    names = sorted(set(names))
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" (and {len(names) - limit} more; {len(names)} in total)"
    return ", ".join(names) if names else "none"


def _pairs(store, query: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = defaultdict(list)
    for r in store.query(PREFIX_BLOCK + query):
        out[r["s"].value].append(r["o"].value)
    return out


def build_documents(store) -> list[str]:
    """One document per occupation, skill, software, person, role, course and ISCO group."""
    label = {
        r["s"].value: r["l"].value
        for r in store.query(PREFIX_BLOCK + "SELECT ?s ?l WHERE { ?s rdfs:label ?l }")
    }

    def names(d: dict[str, list[str]], key: str) -> list[str]:
        return [label.get(v, v) for v in d.get(key, [])]

    code = {k: v[0] for k, v in _pairs(store, "SELECT ?s ?o WHERE { ?s sg:code ?o }").items()}
    alt = _pairs(store, "SELECT ?s ?o WHERE { ?s skos:altLabel ?o }")
    ess = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:requiresSkill ?o }")
    opt = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:optionalSkill ?o }")
    isco = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:iscoGroup ?o }")
    broader_occ = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:broaderOccupation ?o }")
    broader_skill = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:broaderSkill ?o }")
    broader_group = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:broaderGroup ?o }")
    in_group = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:inGroup ?o }")
    match = defaultdict(list)
    for r in store.query(
        PREFIX_BLOCK
        + """SELECT ?s ?p ?o WHERE { VALUES ?p { skos:exactMatch skos:closeMatch skos:broadMatch skos:narrowMatch }
             ?s ?p ?o }"""
    ):
        kind = r["p"].value.rsplit("#", 1)[-1]
        match[r["s"].value].append((kind, r["o"].value))
        match[r["o"].value].append((kind + " (reverse)", r["s"].value))
    in_demand = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:inDemandSoftware ?o }")
    uses = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:usesSoftware ?o }")
    hot = {
        r["s"].value: r["o"].value
        for r in store.query(PREFIX_BLOCK + "SELECT ?s ?o WHERE { ?s sg:hotTechnology ?o }")
    }
    ratings = defaultdict(list)
    for r in store.query(
        PREFIX_BLOCK
        + """SELECT ?o ?s ?imp ?lvl WHERE { ?r sg:ratedFor ?o ; sg:ratedSkill ?s ; sg:importance ?imp .
             OPTIONAL { ?r sg:level ?lvl } }"""
    ):
        lvl = r["lvl"].value if r["lvl"] is not None else "n/a"
        ratings[r["o"].value].append((float(r["imp"].value), label[r["s"].value], lvl))
    has_skill = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:hasSkill ?o }")
    has_role = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:hasRole ?o }")
    teaches = _pairs(store, "SELECT ?s ?o WHERE { ?s sg:teaches ?o }")
    prereq = _pairs(store, "SELECT ?s ?o WHERE { ?o sg:prerequisiteOf ?s }")  # skill -> what it needs first

    def inverse(d):
        inv = defaultdict(list)
        for s, objs in d.items():
            for o in objs:
                inv[o].append(s)
        return inv

    ess_for, opt_for, uses_by, demand_by = inverse(ess), inverse(opt), inverse(uses), inverse(in_demand)
    taught_by, holders, occ_in_group = inverse(teaches), inverse(has_role), inverse(isco)

    types = _pairs(store, "SELECT ?s ?o WHERE { ?s a ?o FILTER(STRSTARTS(STR(?o), STR(sg:))) }")
    docs = []
    for iri, cls in types.items():
        cls = {c.rsplit("#", 1)[-1] for c in cls}
        name = label.get(iri)
        if not name:
            continue
        if "EscoOccupation" in cls:
            m = "; ".join(f"{k} {label.get(o, o)}" for k, o in match.get(iri, []))
            docs.append(
                f"ESCO occupation '{name}' (ESCO code {code.get(iri, '?')}). ISCO group: {_fmt(names(isco, iri))}. "
                f"Broader occupation: {_fmt(names(broader_occ, iri))}. Alternative labels: {_fmt(alt.get(iri, []))}. "
                f"Essential skills ({len(ess.get(iri, []))}): {_fmt(names(ess, iri))}. "
                f"Optional skills: {_fmt(names(opt, iri))}. O*NET crosswalk: {m or 'none'}."
            )
        elif "OnetOccupation" in cls:
            rs = sorted(ratings.get(iri, []), reverse=True)
            rtxt = "; ".join(f"{s} importance {i:.2f} level {lv}" for i, s, lv in rs)
            m = "; ".join(f"{k} {label.get(o, o)}" for k, o in match.get(iri, []))
            docs.append(
                f"O*NET occupation '{name}' (O*NET-SOC code {code.get(iri, '?')}). Skill ratings: {rtxt or 'none'}. "
                f"In-demand software ({len(in_demand.get(iri, []))}): {_fmt(names(in_demand, iri))}. "
                f"Software used: {_fmt(names(uses, iri))}. ESCO crosswalk: {m or 'none'}."
            )
        elif "Software" in cls:
            docs.append(
                f"Software '{name}'. Hot technology: {hot.get(iri, 'unknown')}. Category: {_fmt(names(in_group, iri))}. "
                f"In demand for: {_fmt(names(demand_by, iri))}. "
                f"Used by {len(set(uses_by.get(iri, [])))} O*NET occupations: {_fmt(names(uses_by, iri))}."
            )
        elif cls & {"Knowledge", "Competence", "OnetSkill"} or (
            "Skill" in cls and iri.startswith("https://rithika-sr.github.io/skillgraph/ontology#")
        ):
            narrower = [label.get(s, s) for s, bs in broader_skill.items() if iri in bs]
            docs.append(
                f"Skill '{name}'. Broader skills: {_fmt(names(broader_skill, iri))}. Narrower skills: {_fmt(narrower)}. "
                f"Prerequisites (learn first): {_fmt(names(prereq, iri))}. "
                f"Essential for: {_fmt(names(ess_for, iri))}. Optional for: {_fmt(names(opt_for, iri))}. "
                f"Taught by courses: {_fmt(names(taught_by, iri))}."
            )
        elif "Person" in cls:
            docs.append(
                f"Person '{name}'. Role: {_fmt(names(has_role, iri))}. Skills: {_fmt(names(has_skill, iri))}."
            )
        elif "Role" in cls:
            docs.append(
                f"Role '{name}'. Required skills: {_fmt(names(ess, iri))}. Held by: {_fmt(names(holders, iri))}."
            )
        elif "Course" in cls:
            docs.append(f"Course '{name}'. Teaches: {_fmt(names(teaches, iri))}.")
        elif "IscoGroup" in cls:
            docs.append(
                f"ISCO group '{name}' (code {code.get(iri, '?')}). Broader groups: {_fmt(names(broader_group, iri))}. "
                f"ESCO occupations: {_fmt(names(occ_in_group, iri))}."
            )
        elif "SkillGroup" in cls:
            members = [label.get(s, s) for s, gs in in_group.items() if iri in gs]
            docs.append(f"Group or software category '{name}'. Members: {_fmt(members)}.")
    return sorted(docs)


ANSWER_PROMPT = """Answer the question using only these documents from a knowledge graph of occupations and skills.

{documents}

Question: {question}

Give the answer as a list of exact names or values from the documents (one item for a single answer,
a number for "how many", true/false for yes/no). If the documents don't contain the answer, give your best guess.
Answer in JSON: {{"answers": ["...", "..."]}}"""


class RAG:
    """Plain RAG over one text document per graph entity, answered by the LLM.

    Document embeddings are cached in data/build/embeddings/.
    """

    def __init__(self, store, llm: Ollama, k: int = 8):
        from sentence_transformers import SentenceTransformer

        from .skill_index import MODELS

        self.llm, self.k = llm, k
        self.docs = build_documents(store)
        spec = MODELS["bge"]
        self.prefix = spec["query_prefix"]
        self.model = SentenceTransformer(spec["name"], device="cpu")
        digest = hashlib.sha1("\n".join(self.docs).encode()).hexdigest()[:12]
        cache = BUILD / "embeddings" / f"rag_docs_{digest}.npy"
        if cache.exists():
            self.vectors = np.load(cache)
        else:
            cache.parent.mkdir(parents=True, exist_ok=True)
            self.vectors = self.model.encode(
                self.docs, batch_size=64, normalize_embeddings=True, show_progress_bar=False
            )
            np.save(cache, self.vectors)

    def retrieve(self, question: str) -> list[str]:
        """The k documents closest to the question by embedding."""
        q = self.model.encode([self.prefix + question], normalize_embeddings=True, show_progress_bar=False)[0]
        return [self.docs[i] for i in np.argsort(-(self.vectors @ q))[: self.k]]

    def ask(self, question: str) -> list:
        """Answer a question from the retrieved documents with one LLM call; returns the list of answers."""
        docs = "\n\n".join(f"[{n}] {d}" for n, d in enumerate(self.retrieve(question), 1))
        answers = self.llm.json(ANSWER_PROMPT.format(documents=docs, question=question)).get("answers", [])
        return answers if isinstance(answers, list) else [answers]
