"""Load the graph into Oxigraph and reason with targeted SPARQL rules.

owlrl applies every OWL 2 RL rule to every triple, which is fine for the
1.6K-triple hand-written graph but slow on the real one. This module instead
runs only the rules the SkillGraph ontology actually uses, as SPARQL updates
inside Oxigraph, repeated until nothing new is added:

    subclass typing      ?x a C, C ⊑ D           =>  ?x a D
    sub-properties       ?s p ?o, p ⊑ q          =>  ?s q ?o
    domain / range       ?s p ?o, p has domain D  =>  ?s a D   (range: ?o a R)
    inverse properties   ?s p ?o, p inverse q     =>  ?o q ?s
    transitive props     ?a p ?b, ?b p ?c         =>  ?a p ?c
    defined classes      C ≡ A ⊓ ∃p.B             =>  members of C
    property chains      p1 o p2 ⊑ p              =>  ?x p1 ?y, ?y p2 ?z  =>  ?x p ?z

tests/test_reason.py checks that these rules give exactly the same facts
about our individuals as owlrl does on the hand-written graph.

Consistency is checked afterwards: no individual may belong to two classes
declared disjoint.
"""

from __future__ import annotations

import time
from pathlib import Path

from pyoxigraph import RdfFormat, Store

PREFIXES = """
PREFIX rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:  <http://www.w3.org/2002/07/owl#>
"""

# Each rule is one SPARQL update. FILTER(isIRI(...)) keeps OWL's blank-node
# class expressions (restrictions, lists) out of the materialised facts.
RULES = {
    "subclass": """
        INSERT { ?x a ?super }
        WHERE  { ?c rdfs:subClassOf+ ?super . ?x a ?c .
                 FILTER(isIRI(?super)) FILTER NOT EXISTS { ?x a ?super } }""",
    "subproperty": """
        INSERT { ?s ?super ?o }
        WHERE  { ?p rdfs:subPropertyOf+ ?super . ?s ?p ?o .
                 FILTER(isIRI(?super)) FILTER NOT EXISTS { ?s ?super ?o } }""",
    "domain": """
        INSERT { ?s a ?d }
        WHERE  { ?p rdfs:domain ?d . ?s ?p ?o .
                 FILTER(isIRI(?d)) FILTER NOT EXISTS { ?s a ?d } }""",
    "range": """
        INSERT { ?o a ?r }
        WHERE  { ?p a owl:ObjectProperty ; rdfs:range ?r . ?s ?p ?o .
                 FILTER(isIRI(?r)) FILTER NOT EXISTS { ?o a ?r } }""",
    "inverse": """
        INSERT { ?o ?q ?s }
        WHERE  { { ?p owl:inverseOf ?q } UNION { ?q owl:inverseOf ?p }
                 ?s ?p ?o . FILTER NOT EXISTS { ?o ?q ?s } }""",
    # Two-step chains only: that is all the ontology uses.
    "property_chain": """
        INSERT { ?x ?p ?z }
        WHERE  { ?p owl:propertyChainAxiom ?chain .
                 ?chain rdf:first ?p1 ; rdf:rest ?rest . ?rest rdf:first ?p2 ; rdf:rest rdf:nil .
                 ?x ?p1 ?y . ?y ?p2 ?z . FILTER NOT EXISTS { ?x ?p ?z } }""",
    "defined_class": """
        INSERT { ?x a ?defined }
        WHERE  { ?defined owl:equivalentClass ?expr .
                 ?expr owl:intersectionOf ( ?base ?restriction ) .
                 ?restriction owl:onProperty ?p ; owl:someValuesFrom ?filler .
                 ?x a ?base ; ?p ?y . ?y a ?filler .
                 FILTER NOT EXISTS { ?x a ?defined } }""",
}

# SPARQL property paths can't take a variable predicate, so the transitive
# rule is generated once per transitive property found in the ontology.
TRANSITIVE_TEMPLATE = """
    INSERT {{ ?a <{p}> ?c }}
    WHERE  {{ ?a <{p}> ?b . ?b <{p}>+ ?c .
              FILTER NOT EXISTS {{ ?a <{p}> ?c }} }}"""

DISJOINT_QUERY = (
    PREFIXES
    + """
SELECT DISTINCT ?x ?c1 ?c2 WHERE {
  { ?c1 owl:disjointWith ?c2 }
  UNION
  { ?all a owl:AllDisjointClasses ; owl:members ?list .
    ?list rdf:rest*/rdf:first ?c1 . ?list rdf:rest*/rdf:first ?c2 . FILTER(?c1 != ?c2) }
  ?x a ?c1 , ?c2 .
} LIMIT 20
"""
)


def load(paths: list[Path], store: Store | None = None) -> Store:
    """Bulk-load Turtle or N-Triples files (by extension) into store, or a new Store; return it."""
    if store is None:  # not `store or Store()`: an empty Store is falsy
        store = Store()
    for path in paths:
        fmt = RdfFormat.N_TRIPLES if path.suffix == ".nt" else RdfFormat.TURTLE
        store.bulk_load(path=str(path), format=fmt)
    return store


def transitive_properties(store: Store) -> list[str]:
    """IRIs of the properties declared owl:TransitiveProperty in the store."""
    q = PREFIXES + "SELECT ?p WHERE { ?p a owl:TransitiveProperty }"
    return [row["p"].value for row in store.query(q)]


def materialise(store: Store, max_rounds: int = 10) -> dict:
    """Apply the rules until a whole round adds nothing. Returns timings and counts."""
    rules = dict(RULES)
    for p in transitive_properties(store):
        rules["transitive " + p.rsplit("#", 1)[-1]] = TRANSITIVE_TEMPLATE.format(p=p)
    before = len(store)
    start = time.perf_counter()
    rounds = 0
    while True:
        rounds += 1
        if rounds > max_rounds:
            raise RuntimeError(f"reasoning did not reach a fixpoint in {max_rounds} rounds")
        size = len(store)
        for update in rules.values():
            store.update(PREFIXES + update)
        if len(store) == size:  # a round that adds nothing: done
            break
    return {
        "triples_before": before,
        "triples_after": len(store),
        "inferred": len(store) - before,
        "rounds": rounds,
        "seconds": round(time.perf_counter() - start, 2),
    }


def contradictions(store: Store) -> list[tuple[str, str, str]]:
    """Individuals typed with two disjoint classes (empty list = consistent)."""
    return [(r["x"].value, r["c1"].value, r["c2"].value) for r in store.query(DISJOINT_QUERY)]
