"""Publish the ontology on GitHub Pages so its IRIs resolve.

    python -m skillgraph.ontodoc

Every SkillGraph term is an IRI under https://rithika-sr.github.io/skillgraph/ontology#,
and the repository's docs/ folder is served at https://rithika-sr.github.io/skillgraph/.
This writes:

    docs/ontology/index.html          a reference page with one anchor per term, so
                                      .../ontology#SkillAssertion opens that entry
    docs/ontology/*.ttl               the ontology and shapes, as Turtle
    docs/ontology/<version>/          the same files, frozen for the version IRI
    docs/ontology/real/, <version>/real/, docs/shapes/
                                      small pages for the other ontology IRIs

GitHub Pages can't do content negotiation, so a client asking for Turtle at a
term IRI gets the HTML page; the page links to the .ttl files.
"""

from __future__ import annotations

import html
import shutil

import yaml
from rdflib import OWL, RDF, RDFS, BNode, Graph, URIRef
from rdflib.collection import Collection
from rdflib.namespace import SKOS

from .config import ONTOLOGY, REAL_ONTOLOGY, REAL_SHAPES, ROOT

SG = "https://rithika-sr.github.io/skillgraph/ontology#"
DOCS = ROOT / "docs"
OUT = DOCS / "ontology"
FILES = {
    "skillgraph.ttl": ONTOLOGY,
    "skillgraph_real.ttl": REAL_ONTOLOGY,
    "skillgraph.shapes.ttl": ROOT / "ontology" / "skillgraph.shapes.ttl",
    "skillgraph_real.shapes.ttl": REAL_SHAPES,
    "competency_questions.yaml": ROOT / "ontology" / "competency_questions.yaml",
}
PREFIXES = {
    SG: "sg:",
    str(RDFS): "rdfs:",
    str(OWL): "owl:",
    "http://www.w3.org/2001/XMLSchema#": "xsd:",
    str(SKOS): "skos:",
    "http://www.w3.org/ns/prov#": "prov:",
    "http://purl.org/dc/terms/": "dcterms:",
    "http://www.w3.org/ns/dcat#": "dcat:",
    "http://rdfs.org/ns/void#": "void:",
}

CSS = """
:root { --bg:#f6f6f4; --surface:#fff; --border:#e2e2df; --text:#1a1a1a; --text-2:#5c5c5c; --link:#2370cd;
        --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; color-scheme: light dark; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#111; --surface:#191919; --border:#2e2e2e; --text:#ececec; --text-2:#a8a8a8; --link:#6aabf1; } }
body { margin:0; background:var(--bg); color:var(--text);
       font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
main { max-width: 880px; margin: 0 auto; padding: 40px 20px 80px; }
h1 { font-size: 28px; margin: 0 0 4px; } h2 { font-size: 20px; margin: 40px 0 12px; }
a { color: var(--link); text-decoration: none; } a:hover { text-decoration: underline; }
.meta, .muted { color: var(--text-2); } code { font-family: var(--mono); font-size: 13px; }
nav { display:flex; flex-wrap:wrap; gap:6px 14px; margin: 16px 0 0; }
.term { background:var(--surface); border:1px solid var(--border); border-radius:10px; padding:14px 16px; margin:10px 0; }
.term:target { outline: 2px solid var(--link); }
.term h3 { margin:0; font-size:16px; } .term h3 code { color: var(--text-2); font-weight: 400; margin-left: 8px; }
.term p { margin: 6px 0; } dl { display:grid; grid-template-columns: 130px 1fr; gap: 2px 12px; margin: 8px 0 0; }
dt { color: var(--text-2); } dd { margin: 0; }
table { border-collapse: collapse; width: 100%; } td, th { text-align:left; padding: 6px 8px; border-top: 1px solid var(--border); vertical-align: top; }
"""


def short(term) -> str:
    """Prefixed name for a term (sg:, rdfs:, owl:, ...) or its full IRI if no prefix fits."""
    s = str(term)
    for ns, p in PREFIXES.items():
        if s.startswith(ns):
            return p + s[len(ns) :]
    return s


def link(term) -> str:
    """HTML link for a term: to its anchor on the page for sg: terms, else to its IRI."""
    if isinstance(term, BNode):
        return "<em>(class expression)</em>"
    s = str(term)
    if s.startswith(SG):
        return f'<a href="#{html.escape(s[len(SG) :])}"><code>{html.escape(short(term))}</code></a>'
    return f'<a href="{html.escape(s)}"><code>{html.escape(short(term))}</code></a>'


def text(g: Graph, term, prop) -> str:
    """HTML-escaped value of prop on term, or an empty string."""
    v = g.value(term, prop)
    return html.escape(str(v)) if v is not None else ""


def term_card(g: Graph, term: URIRef, rows: list[tuple[str, str]]) -> str:
    """HTML entry for one sg: term: label, name, comment and the non-empty rows, anchored by its name."""
    name = str(term)[len(SG) :]
    comment = text(g, term, RDFS.comment) or text(g, term, SKOS.definition)
    dl = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows if v)
    return (
        f'<div class="term" id="{html.escape(name)}"><h3>{text(g, term, RDFS.label) or name}'
        f"<code>sg:{html.escape(name)}</code></h3><p>{comment}</p>"
        + (f"<dl>{dl}</dl>" if dl else "")
        + "</div>"
    )


def links(terms) -> str:
    """Comma-separated HTML links for terms, sorted by IRI."""
    return ", ".join(link(t) for t in sorted(terms, key=str))


def class_rows(g: Graph, c) -> list[tuple[str, str]]:
    """Rows for a class entry: superclasses, subclasses, disjoint classes, definitions and properties."""
    disjoint = set(g.objects(c, OWL.disjointWith)) | set(g.subjects(OWL.disjointWith, c))
    for node in g.subjects(RDF.type, OWL.AllDisjointClasses):
        members = list(Collection(g, g.value(node, OWL.members)))
        if c in members:
            disjoint |= set(members) - {c}
    rows = [
        ("subclass of", links(o for o in g.objects(c, RDFS.subClassOf) if isinstance(o, URIRef))),
        ("subclasses", links(g.subjects(RDFS.subClassOf, c))),
        ("disjoint with", links(disjoint)),
    ]
    for eq in g.objects(c, OWL.equivalentClass):
        one_of = g.value(eq, OWL.oneOf)
        if one_of is not None:
            rows.append(("one of", links(Collection(g, one_of))))
        elif g.value(eq, OWL.intersectionOf) is not None:
            rows.append(("defined as", "a necessary and sufficient definition (see the Turtle)"))
    used_as_domain = links(g.subjects(RDFS.domain, c))
    rows.append(("properties", used_as_domain))
    return rows


def property_rows(g: Graph, p) -> list[tuple[str, str]]:
    """Rows for a property entry: domain, range, super-property, inverse, characteristics and chains."""
    kinds = {OWL.TransitiveProperty: "transitive", OWL.FunctionalProperty: "functional"}
    traits = [name for kind, name in kinds.items() if (p, RDF.type, kind) in g]
    rows = [
        ("domain", links(g.objects(p, RDFS.domain))),
        ("range", links(g.objects(p, RDFS.range))),
        ("sub-property of", links(g.objects(p, RDFS.subPropertyOf))),
        ("inverse of", links(set(g.objects(p, OWL.inverseOf)) | set(g.subjects(OWL.inverseOf, p)))),
        ("characteristics", ", ".join(traits)),
    ]
    for chain in g.objects(p, OWL.propertyChainAxiom):
        rows.append(("property chain", " ∘ ".join(link(x) for x in Collection(g, chain))))
    return rows


def render(g: Graph, cqs: list[dict]) -> str:
    """The full ontology reference page as HTML: ontologies, terms, competency questions and reused terms."""

    def own(kind):
        return sorted((t for t in g.subjects(RDF.type, kind) if str(t).startswith(SG)), key=str)

    classes = own(OWL.Class)
    obj, data = own(OWL.ObjectProperty), own(OWL.DatatypeProperty)
    declared = set(classes) | set(obj) | set(data) | set(own(OWL.AnnotationProperty))
    individuals = sorted({s for s in g.subjects(RDF.type, None) if str(s).startswith(SG)} - declared, key=str)
    reused = sorted(
        {
            t
            for k in (OWL.Class, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty)
            for t in g.subjects(RDF.type, k)
            if isinstance(t, URIRef) and not str(t).startswith(SG)
        },
        key=short,
    )
    onts = sorted(g.subjects(RDF.type, OWL.Ontology), key=str)
    version = g.value(onts[0], OWL.versionInfo)

    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>SkillGraph ontology {version}</title><style>{CSS}</style></head><body><main>",
        "<h1>SkillGraph ontology</h1>",
        f"<p class='meta'>Version {version} · namespace <code>{SG}</code> · by Rithika Sankar Rajeswari</p>",
        "<p>People, the skills they have and how well, the roles and occupations that need them, and where every "
        "fact comes from. It extends a hand-written teaching ontology with what "
        "<a href='https://esco.ec.europa.eu/'>ESCO</a> and "
        "<a href='https://www.onetcenter.org/database.html'>O*NET</a> need. "
        "<a href='https://github.com/rithika-sr/skillgraph'>Source and tests on GitHub</a>.</p>",
        "<p>Turtle: " + ", ".join(f"<a href='{n}'>{n}</a>" for n in FILES) + "</p>",
        "<nav><a href='#classes'>Classes</a><a href='#object-properties'>Object properties</a>"
        "<a href='#datatype-properties'>Datatype properties</a><a href='#individuals'>Individuals</a>"
        "<a href='#competency-questions'>Competency questions</a><a href='#reused'>Reused terms</a></nav>",
        "<h2>Ontologies</h2><table>",
    ]
    for o in onts:
        parts.append(
            f"<tr><td><code>{html.escape(str(o))}</code></td><td>{text(g, o, RDFS.label)}<br>"
            f"<span class='muted'>version IRI <code>{html.escape(str(g.value(o, OWL.versionIRI)))}</code>"
            + (f" · imports {links(g.objects(o, OWL.imports))}" if (o, OWL.imports, None) in g else "")
            + "</span></td></tr>"
        )
    parts.append("</table>")
    parts.append(f"<h2 id='classes'>Classes ({len(classes)})</h2>")
    parts += [term_card(g, c, class_rows(g, c)) for c in classes]
    parts.append(f"<h2 id='object-properties'>Object properties ({len(obj)})</h2>")
    parts += [term_card(g, p, property_rows(g, p)) for p in obj]
    parts.append(f"<h2 id='datatype-properties'>Datatype properties ({len(data)})</h2>")
    parts += [term_card(g, p, property_rows(g, p)) for p in data]
    parts.append(f"<h2 id='individuals'>Individuals ({len(individuals)})</h2>")
    parts += [
        term_card(
            g,
            i,
            [
                ("type", links(t for t in g.objects(i, RDF.type) if isinstance(t, URIRef))),
                ("ordinal", text(g, i, URIRef(SG + "ordinal"))),
            ],
        )
        for i in individuals
    ]
    parts.append(
        f"<h2 id='competency-questions'>Competency questions ({len(cqs)})</h2>"
        "<p>What the ontology must answer. Each has a SPARQL query that the test suite runs on a small fixture "
        "(<a href='competency_questions.yaml'>competency_questions.yaml</a>).</p><table>"
    )
    for cq in cqs:
        parts.append(
            f"<tr><td>{cq['id']}</td><td>{html.escape(cq['question'])}<br>"
            f"<span class='muted'>{html.escape(', '.join(cq['needs']))}</span></td></tr>"
        )
    parts.append("</table>")
    parts.append(
        "<h2 id='reused'>Reused terms</h2><p>Declared so the ontology stays in OWL 2 DL, with no new axioms: "
        "their meaning stays their owners'.</p><p>" + ", ".join(link(t) for t in reused) + "</p>"
    )
    parts.append("</main></body></html>")
    return "\n".join(parts)


def redirect(target: str) -> str:
    """A minimal HTML page that redirects to target."""
    return (
        f"<!DOCTYPE html><meta charset='utf-8'><title>SkillGraph</title>"
        f"<meta http-equiv='refresh' content='0; url={target}'><a href='{target}'>{target}</a>"
    )


def main() -> None:
    """Write the ontology page and Turtle files to docs/ontology/ (current and versioned), docs/shapes/."""
    g = Graph().parse(ONTOLOGY).parse(REAL_ONTOLOGY)
    cqs = yaml.safe_load(FILES["competency_questions.yaml"].read_text())
    version = str(g.value(URIRef(SG.rstrip("#")), OWL.versionInfo))
    frozen = OUT / version
    for folder in (OUT, frozen, OUT / "real", frozen / "real", DOCS / "shapes"):
        folder.mkdir(parents=True, exist_ok=True)
    page = render(g, cqs)
    (OUT / "index.html").write_text(page, encoding="utf-8")
    (frozen / "index.html").write_text(page, encoding="utf-8")
    for name, src in FILES.items():
        shutil.copyfile(src, OUT / name)
        shutil.copyfile(src, frozen / name)
    (OUT / "real" / "index.html").write_text(redirect("../#classes"))
    (frozen / "real" / "index.html").write_text(redirect("../#classes"))
    (DOCS / "shapes" / "index.html").write_text(redirect("../ontology/skillgraph_real.shapes.ttl"))
    n = sum(1 for _ in g.subjects(RDF.type, None) if str(_).startswith(SG))
    print(f"wrote {OUT.relative_to(ROOT)}/ (version {version}, {n} typed sg: terms)")


if __name__ == "__main__":
    main()
