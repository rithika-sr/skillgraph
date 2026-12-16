"""Answer plain-English questions by writing SPARQL with a local LLM.

    python -m skillgraph.nl2sparql "Which essential skills does the ESCO occupation data analyst require?"

Pipeline for one question:
  1. entities  the LLM lists the names the question mentions; each name is
               looked up among the graph's labels (exact, case-insensitive,
               then nearest by embedding), so the model sees real labels,
               classes and IRIs instead of guessing them
  2. generate  the LLM writes a SELECT query from a schema summary built from
               the ontology, the candidate entities and four worked examples
  3. execute   the query runs in a separate process with a time limit, so a
               runaway query can't hang the system
  4. repair    if it fails to parse, errors, times out or returns nothing, the
               error goes back to the LLM once for a corrected query
"""

from __future__ import annotations

import multiprocessing as mp
import re
import sys
from dataclasses import dataclass, field

from rdflib import OWL, RDF, RDFS, Graph

from .config import ONTOLOGY, REAL_ONTOLOGY
from .extraction import Ollama

PREFIXES = {
    "sg": "https://rithika-sr.github.io/skillgraph/ontology#",
    "sgr": "https://rithika-sr.github.io/skillgraph/id/",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "prov": "http://www.w3.org/ns/prov#",
}
PREFIX_BLOCK = "\n".join(f"PREFIX {p}: <{iri}>" for p, iri in PREFIXES.items())

# Classes whose members the entity lookup can return, with a readable name.
ENTITY_CLASSES = {
    "EscoOccupation": "ESCO occupation",
    "OnetOccupation": "O*NET occupation",
    "Knowledge": "ESCO knowledge",
    "Competence": "ESCO skill",
    "OnetSkill": "O*NET skill",
    "Software": "software (O*NET)",
    "IscoGroup": "ISCO group",
    "SkillGroup": "skill group / software category",
    "Person": "person",
    "Course": "course",
}
HAND_WRITTEN = "https://rithika-sr.github.io/skillgraph/ontology#"  # roles and skills of the hand-written graph live here


# ---------------------------------------------------------------- schema


def schema_summary(paths=(ONTOLOGY, REAL_ONTOLOGY)) -> str:
    """Classes and properties of the SkillGraph ontology, one line each, from the ontology files."""
    g = Graph()
    for p in paths:
        g.parse(p)
    sg = PREFIXES["sg"]

    def short(t) -> str:
        t = str(t)
        for p, iri in PREFIXES.items():
            if t.startswith(iri):
                return f"{p}:{t[len(iri) :]}"
        return t

    def comment(t) -> str:
        c = str(g.value(t, RDFS.comment) or "")
        return c.split(". ")[0].rstrip(".")[:150]

    lines = ["Classes (rdfs:subClassOf shown as <):"]
    for c in sorted(set(g.subjects(RDF.type, OWL.Class)), key=str):
        if not str(c).startswith(sg) or c in (OWL.Thing,):
            continue
        supers = [short(s) for s in g.objects(c, RDFS.subClassOf) if str(s).startswith(sg)]
        sup = f" < {', '.join(supers)}" if supers else ""
        lines.append(f"  {short(c)}{sup}: {comment(c)}")
    lines.append("Properties (domain -> range):")
    for kind in (OWL.ObjectProperty, OWL.DatatypeProperty):
        for p in sorted(set(g.subjects(RDF.type, kind)), key=str):
            if not str(p).startswith(sg):
                continue
            d = g.value(p, RDFS.domain)
            r = g.value(p, RDFS.range)
            extra = " (transitive)" if (p, RDF.type, OWL.TransitiveProperty) in g else ""
            sub = g.value(p, RDFS.subPropertyOf)
            extra += f" (sub-property of {short(sub)})" if sub else ""
            dr = f"{short(d) if d else 'any'} -> {short(r) if r else 'any'}"
            lines.append(f"  {short(p)}: {dr}{extra}. {comment(p)}")
    lines.append(
        "Other: every entity has exactly one rdfs:label. skos:altLabel holds alternative names. "
        "The ESCO-O*NET crosswalk links an sg:EscoOccupation to an sg:OnetOccupation with "
        "skos:exactMatch, skos:closeMatch, skos:broadMatch (the O*NET one is broader) or skos:narrowMatch. "
        "Inferred facts are already in the graph: transitive links are closed and subclass types are added."
    )
    return "\n".join(lines)


# ---------------------------------------------------------------- entities


@dataclass
class Entity:
    """A labelled graph entity that the question's mentions can be matched to."""

    iri: str
    label: str
    kind: str


class EntityIndex:
    """Every labelled entity of the classes in ENTITY_CLASSES, plus hand-written roles and skills."""

    def __init__(self, store, embed_model: str = "bge"):
        from .skill_index import MODELS

        rows = store.query(
            PREFIX_BLOCK
            + """
            SELECT ?e ?label ?c WHERE {
              ?e rdfs:label ?label ; a ?c .
              FILTER(STRSTARTS(STR(?c), "https://rithika-sr.github.io/skillgraph/ontology#"))
            }"""
        )
        best: dict[str, Entity] = {}
        for r in rows:
            iri, label, cls = r["e"].value, r["label"].value, r["c"].value.rsplit("#", 1)[-1]
            kind = ENTITY_CLASSES.get(cls)
            if kind is None and iri.startswith(HAND_WRITTEN) and cls in ("Role", "Skill"):
                kind = f"hand-written {cls.lower()}"
            if kind is None:
                continue
            # keep the most specific readable kind per entity (ESCO occupation over hand-written role)
            if iri not in best or best[iri].kind.startswith("hand-written"):
                best[iri] = Entity(iri, label, kind)
        self.entities = sorted(best.values(), key=lambda e: (e.label, e.iri))
        self.by_lower: dict[str, list[Entity]] = {}
        for e in self.entities:
            self.by_lower.setdefault(e.label.lower(), []).append(e)

        from sentence_transformers import SentenceTransformer

        spec = MODELS[embed_model]
        self.prefix = spec["query_prefix"]
        self.model = SentenceTransformer(spec["name"], device="cpu")
        self.vectors = self.model.encode(
            [e.label for e in self.entities],
            batch_size=256,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

    def lookup(self, mentions: list[str], per_mention: int = 4) -> list[Entity]:
        """Candidate entities for the names a question mentions.

        For each mention: entities whose label matches exactly (case-insensitive),
        then up to per_mention more by embedding similarity. Duplicates are dropped.
        """
        out: list[Entity] = []
        if not mentions:
            return out
        q = self.model.encode(
            [self.prefix + m for m in mentions], normalize_embeddings=True, show_progress_bar=False
        )
        scores = q @ self.vectors.T
        for row, m in enumerate(mentions):
            found = list(self.by_lower.get(m.lower().strip(), []))
            for i in scores[row].argsort()[::-1]:
                if len(found) >= per_mention + len(self.by_lower.get(m.lower().strip(), [])):
                    break
                if self.entities[i] not in found:
                    found.append(self.entities[i])
            out += [e for e in found if e not in out]
        return out


# ---------------------------------------------------------------- prompts

MENTION_PROMPT = """List the names of specific things this question mentions: occupations, roles, skills,
software, people, courses, groups. Copy them as written. People can be named ("Ada") or described
("the junior engineer"): list both kinds. Leave out generic words like "skills" or "occupations".

Answer in JSON: {{"mentions": ["...", "..."]}}

Question: {question}"""

EXAMPLES = """Example questions and queries (about other entities than the real question):

Q: Which optional skills does the ESCO occupation statistician have?
SELECT ?answer WHERE { ?o a sg:EscoOccupation ; rdfs:label "statistician" ; sg:optionalSkill ?s . ?s rdfs:label ?answer }

Q: How many skills does Farid have?
SELECT (COUNT(DISTINCT ?s) AS ?answer) WHERE { ?p a sg:Person ; rdfs:label "Farid" ; sg:hasSkill ?s }

Q: What level of Writing does O*NET give Statisticians?
SELECT ?answer WHERE { ?r sg:ratedFor ?o ; sg:ratedSkill ?s ; sg:level ?answer .
  ?o rdfs:label "Statisticians" . ?s rdfs:label "Writing" }

Q: Which skills does Elena's role require that Elena doesn't have?
SELECT ?answer WHERE { ?p rdfs:label "Elena" ; sg:hasRole ?r . ?r sg:requiresSkill ?s . ?s rdfs:label ?answer .
  FILTER NOT EXISTS { ?p sg:hasSkill ?s } }"""

GENERATE_PROMPT = """You write SPARQL 1.1 queries for a knowledge graph of occupations, skills, people and courses.

{schema}

These prefixes are already declared: sg, sgr, rdfs, rdf, skos, xsd, prov.

Entities that may be mentioned in the question (label, kind, IRI):
{entities}

{examples}

How the graph is shaped:
- ?x sg:prerequisiteOf ?y means: learn ?x before ?y. The prerequisites of Y are the ?x in {{ ?x sg:prerequisiteOf Y }}.
- A skill rating is its own node: ?r sg:ratedFor ?onetOccupation ; sg:ratedSkill ?skill ; sg:importance ?i ; sg:level ?l .
- Transitive properties (sg:broaderSkill, sg:broaderGroup, sg:prerequisiteOf) are already closed by the reasoner:
  use them directly, without * or + (a * path would also return the starting entity).
- Several entities can share a name: a hand-written skill, an ESCO skill and O*NET software can all be called
  "Python". Pick the entity whose kind fits the question (software questions -> software (O*NET)).
- For "no ..." / "not ..." questions use FILTER NOT EXISTS {{ ... }}. For "any of several properties" use a
  property path such as skos:exactMatch|skos:closeMatch.

Rules:
- Return one SELECT query whose answer column is named ?answer (the thing asked for, as labels where possible).
- Match entities by their exact rdfs:label from the list above, or by IRI.
- Use COUNT(DISTINCT ...) for "how many"; use ORDER BY ... LIMIT 1 for "which ... the most".
- For yes/no questions, return the value of the property that answers it.
- Add no FILTER the question does not ask for.

Answer in JSON: {{"sparql": "SELECT ..."}}

Question: {question}"""

REPAIR_PROMPT = """{previous}

Your query was:
{query}

Running it gave: {problem}
Find the cause and write a corrected query that differs from the one above. Answer in JSON: {{"sparql": "SELECT ..."}}"""


# ---------------------------------------------------------------- execution


def _worker(conn) -> None:
    """Child process: build the graph once, then answer queries until told to stop."""
    from .gaps import _value
    from .pipeline import open_store

    store, _ = open_store()
    labels: dict[str, str] = {}
    for r in store.query("SELECT ?s ?l WHERE { ?s <http://www.w3.org/2000/01/rdf-schema#label> ?l }"):
        labels.setdefault(r["s"].value, r["l"].value)
    conn.send("ready")
    while True:
        query = conn.recv()
        if query is None:
            return
        try:
            result = store.query(query)
            if isinstance(result, bool) or type(result).__name__ == "QueryBoolean":
                conn.send(("ok", ["answer"], [[bool(result)]], {}))
                continue
            names = [v.value for v in result.variables]
            rows = [[_value(sol[n]) for n in names] for sol in result]
            seen = {v for row in rows for v in row if isinstance(v, str) and v in labels}
            conn.send(("ok", names, rows[:2000], {v: labels[v] for v in seen}))
        except Exception as exc:  # parse errors, type errors: reported to the LLM
            conn.send(("error", str(exc)[:500], None, None))


class SafeExecutor:
    """Runs SPARQL in a child process; kills and restarts it after `timeout` seconds."""

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self.ctx = mp.get_context("spawn")
        self._start()

    def _start(self) -> None:
        self.parent, child = self.ctx.Pipe()
        self.proc = self.ctx.Process(target=_worker, args=(child,), daemon=True)
        self.proc.start()
        if self.parent.recv() != "ready":
            raise RuntimeError("query worker failed to start")

    def run(self, query: str) -> dict:
        """Run a query in the worker and return its result as a dict.

        status is "ok" (with columns, rows capped at 2000, and labels for IRIs in the
        rows), "error" or "timeout"; on timeout the worker is killed and restarted.
        """
        self.parent.send(query)
        if not self.parent.poll(self.timeout):
            self.proc.kill()
            self.proc.join()
            self._start()
            return {"status": "timeout", "error": f"timed out after {self.timeout:.0f} s"}
        status, a, b, c = self.parent.recv()
        if status == "error":
            return {"status": "error", "error": a}
        return {"status": "ok", "columns": a, "rows": b, "labels": c}

    def close(self) -> None:
        """Tell the worker to stop, and kill it if it has not exited after 5 seconds."""
        try:
            self.parent.send(None)
            self.proc.join(timeout=5)
        finally:
            if self.proc.is_alive():
                self.proc.kill()


# ---------------------------------------------------------------- the pipeline


def with_prefixes(query: str) -> str:
    """Add the standard PREFIX lines the query doesn't declare itself."""
    declared = set(re.findall(r"PREFIX\s+(\w+):", query, flags=re.I))
    missing = [f"PREFIX {p}: <{iri}>" for p, iri in PREFIXES.items() if p not in declared]
    return "\n".join(missing + [query])


@dataclass
class Answer:
    """A question with its generated query, its result, the entities shown and whether it was repaired."""

    question: str
    query: str = ""
    result: dict = field(default_factory=dict)
    entities: list[Entity] = field(default_factory=list)
    repaired: bool = False


class NL2SPARQL:
    """The question-answering pipeline: entity lookup, query generation, execution and one repair."""

    def __init__(self, llm: Ollama, executor: SafeExecutor, entities: EntityIndex | None, schema: str):
        self.llm, self.executor, self.index, self.schema = llm, executor, entities, schema

    def ask(self, question: str, use_entities: bool = True, repair: bool = True) -> Answer:
        """Answer a question by generating and running SPARQL.

        use_entities adds an LLM mention step and entity lookup to the prompt; repair
        sends a failed or empty result back to the LLM once and runs the corrected
        query if it differs. Makes up to three LLM calls.
        """
        ans = Answer(question)
        if use_entities and self.index is not None:
            mentions = self.llm.json(MENTION_PROMPT.format(question=question)).get("mentions", [])
            mentions = [m for m in mentions if isinstance(m, str) and m.strip()][:6]
            ans.entities = self.index.lookup(mentions)
        listing = "\n".join(f"  {e.label!r} | {e.kind} | <{e.iri}>" for e in ans.entities) or "  (none given)"
        prompt = GENERATE_PROMPT.format(
            schema=self.schema, entities=listing, examples=EXAMPLES, question=question
        )
        ans.query = str(self.llm.json(prompt).get("sparql", "")).strip()
        ans.result = (
            self.executor.run(with_prefixes(ans.query))
            if ans.query
            else {"status": "error", "error": "no query"}
        )
        if repair and self._needs_repair(ans.result):
            problem = ans.result.get("error") or "no rows"
            fix = self.llm.json(REPAIR_PROMPT.format(previous=prompt, query=ans.query, problem=problem))
            new_query = str(fix.get("sparql", "")).strip()
            if new_query and new_query != ans.query:
                ans.query, ans.repaired = new_query, True
                ans.result = self.executor.run(with_prefixes(new_query))
        return ans

    @staticmethod
    def _needs_repair(result: dict) -> bool:
        return result.get("status") != "ok" or not result.get("rows")


def main() -> None:
    """Answer the question given on the command line (or a default one) and print the query and rows."""
    from .pipeline import open_store

    question = (
        " ".join(sys.argv[1:]) or "Which essential skills does the ESCO occupation data analyst require?"
    )
    store, _ = open_store()
    system = NL2SPARQL(Ollama(), SafeExecutor(), EntityIndex(store), schema_summary())
    ans = system.ask(question)
    print(ans.query)
    res = ans.result
    if res["status"] != "ok":
        print(res["status"], res.get("error"))
    elif not res["rows"]:
        print("   (no rows: the query ran but matched nothing)")
    else:
        for row in res["rows"][:20]:
            print("  ", [res["labels"].get(v, v) if isinstance(v, str) else v for v in row])
    system.executor.close()


if __name__ == "__main__":
    main()
