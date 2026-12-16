"""Build an interactive pyvis view of SkillGraph.

Pipeline:
  1. load the OWL ontology and the real data with rdflib
  2. run the owlrl reasoner, so inferred facts are available
  3. keep only what a person wants to see: our individuals and the five
     relationships between them (no classes, blank nodes or OWL bookkeeping)
  4. style nodes by class, and edges by whether they were written or inferred
  5. highlight Ben's skill gap, found with a SPARQL query, not hard-coded
  6. write a self-contained HTML page with a legend to docs/skillgraph.html

Run from the repository root:  python src/visualize.py
"""

from pathlib import Path

import owlrl
from pyvis.network import Network
from rdflib import Graph, Namespace, RDF, RDFS, URIRef

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "docs" / "skillgraph.html"
SG = Namespace("https://rithika-sr.github.io/skillgraph/ontology#")

# Node classes, most specific first. Colours are the first six slots of a
# colour-blind-checked categorical palette, in fixed order. Shape is a second
# cue for the four top-level kinds, so identity never depends on colour alone.
NODE_STYLES = [
    # (class,               legend name,          colour,    shape)
    (SG.SemanticWebSkill, "Semantic Web skill", "#008a17", "triangle"),
    (SG.QuerySkill,       "Query skill",        "#ee7fac", "triangle"),
    (SG.ProgrammingSkill, "Programming skill",  "#f2a600", "triangle"),
    (SG.Course,           "Course",             "#00b894", "square"),
    (SG.Role,             "Role",               "#f47230", "diamond"),
    (SG.Person,           "Person",             "#257de0", "dot"),
]
LEGEND_ORDER = ["Person", "Role", "Course", "Programming skill", "Query skill", "Semantic Web skill"]

# The relationships worth drawing. sg:requires is left out on purpose: it is
# the inverse of sg:prerequisiteOf, so drawing both would show every
# prerequisite link twice, pointing in opposite directions.
EDGE_PROPERTIES = [SG.hasSkill, SG.hasRole, SG.requiresSkill, SG.teaches, SG.prerequisiteOf]

INK = "#1a1a1a"           # text and the highlighted gap path
EDGE_WRITTEN = "#8c8c8c"  # neutral: hue is reserved for node classes
EDGE_INFERRED = "#8c8c8c"

GAP_QUERY = """
PREFIX sg: <https://rithika-sr.github.io/skillgraph/ontology#>
SELECT ?person ?role ?skill ?course
WHERE {
    ?person a sg:Person ;
            sg:hasRole ?role .
    ?role   sg:requiresSkill ?skill .
    FILTER NOT EXISTS { ?person sg:hasSkill ?skill }
    ?course a sg:Course ;
            sg:teaches ?skill .
}
"""


def short(term):
    return str(term).split("#")[-1]


def load_graphs():
    """Return (ontology, written data, reasoned graph)."""
    ontology = Graph().parse(ROOT / "ontology" / "skillgraph.owl.ttl")
    written = Graph().parse(ROOT / "data" / "skillgraph.ttl")
    reasoned = Graph()
    reasoned += ontology
    reasoned += written
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(reasoned)
    return ontology, written, reasoned


def is_ours(term):
    """True for named SkillGraph resources; False for blank nodes, literals, OWL/RDF terms."""
    return isinstance(term, URIRef) and str(term).startswith(str(SG))


def find_gap_path(reasoned):
    """Edges and nodes of every person -> role -> missing skill <- course path."""
    nodes, edges, missing = set(), set(), set()
    for person, role, skill, course in reasoned.query(GAP_QUERY):
        nodes |= {person, role, skill, course}
        edges |= {(person, SG.hasRole, role), (role, SG.requiresSkill, skill), (course, SG.teaches, skill)}
        missing.add((person, skill))
    return nodes, edges, missing


def node_tooltip(node, ontology, written, reasoned, display_class):
    label = reasoned.value(node, RDFS.label) or short(node)
    our_types = sorted(
        (t for t in reasoned.objects(node, RDF.type) if any(t == c for c, *_ in NODE_STYLES)), key=short
    )
    lines = [str(label)]
    type_names = []
    for t in our_types:
        name = str(ontology.value(t, RDFS.label) or short(t))
        type_names.append(name if (node, RDF.type, t) in written else f"{name} (inferred)")
    if SG.SemanticWebRole in set(reasoned.objects(node, RDF.type)):
        type_names.append("Semantic Web role (inferred)")
    lines.append("Type: " + ", ".join(type_names))
    comment = reasoned.value(node, RDFS.comment)
    if comment:
        lines += ["", str(comment)]
    else:
        # Individuals carry no rdfs:comment of their own; show the class's instead.
        class_comment = ontology.value(display_class, RDFS.comment)
        if class_comment:
            lines += ["", f"{ontology.value(display_class, RDFS.label)}: {class_comment}"]
    return "\n".join(lines)


def edge_tooltip(prop, ontology, inferred):
    label = ontology.value(prop, RDFS.label) or short(prop)
    comment = ontology.value(prop, RDFS.comment) or ""
    source = "Inferred by the reasoner" if inferred else "Written in data/skillgraph.ttl"
    return f"{label}\n{source}\n\n{comment}"


def build_network(ontology, written, reasoned):
    gap_nodes, gap_edges, gap_missing = find_gap_path(reasoned)
    # No font_color here: pyvis would use it to overwrite each node's own font settings.
    net = Network(height="720px", width="100%", directed=True, bgcolor="#ffffff", cdn_resources="in_line")

    # ---- nodes: every SkillGraph individual that has one of our classes ----
    stats = {"nodes": 0, "written edges": 0, "inferred edges": 0}
    individuals = sorted({s for s in reasoned.subjects(RDF.type, None) if is_ours(s)}, key=short)
    drawn = set()
    for node in individuals:
        types = set(reasoned.objects(node, RDF.type))
        style = next((s for s in NODE_STYLES if s[0] in types), None)
        if style is None:
            continue  # a class or property, not an individual
        cls, _, colour, shape = style
        type_inferred = (node, RDF.type, cls) not in written
        on_gap = node in gap_nodes
        net.add_node(
            str(node),
            label=str(reasoned.value(node, RDFS.label) or short(node)),
            title=node_tooltip(node, ontology, written, reasoned, cls),
            shape=shape,
            size=22 if cls in (SG.Person, SG.Role) else 18,
            color={"background": colour, "border": INK if on_gap else colour,
                   "highlight": {"background": colour, "border": INK},
                   "hover": {"background": colour, "border": INK}},
            borderWidth=4 if on_gap else 1,
            shapeProperties={"borderDashes": [4, 3] if type_inferred else False},
            # A white box behind each label: nodes are drawn after edges, so this hides lines passing underneath.
            font={"color": INK, "size": 15, "face": "Helvetica, Arial, sans-serif",
                  "background": "rgba(255,255,255,0.92)"},
        )
        drawn.add(node)
        stats["nodes"] += 1

    # ---- edges: the five relationships, between drawn individuals only ----
    for prop in EDGE_PROPERTIES:
        for s, o in reasoned.subject_objects(prop):
            if s not in drawn or o not in drawn or s == o:
                continue
            inferred = (s, prop, o) not in written
            on_gap = (s, prop, o) in gap_edges
            net.add_edge(
                str(s), str(o),
                label=short(prop),
                title=edge_tooltip(prop, ontology, inferred),
                color=INK if on_gap else (EDGE_INFERRED if inferred else EDGE_WRITTEN),
                width=4 if on_gap else 1.5,
                dashes=[6, 6] if inferred else False,
            )
            stats["inferred edges" if inferred else "written edges"] += 1

    # ---- the gap itself: not a triple in the graph, but the query's answer ----
    for person, skill in gap_missing:
        net.add_edge(
            str(person), str(skill),
            label="missing skill",
            title="Skill gap: the role requires this skill and the person's profile doesn't show it\n(SPARQL FILTER NOT EXISTS)",
            color=INK, width=3, dashes=[2, 6],
        )

    net.set_options("""
    {
      "layout": {"randomSeed": 7},
      "physics": {
        "solver": "forceAtlas2Based",
        "forceAtlas2Based": {"gravitationalConstant": -110, "springLength": 180, "springConstant": 0.05, "avoidOverlap": 0.6},
        "stabilization": {"iterations": 400}
      },
      "edges": {
        "arrows": {"to": {"enabled": true, "scaleFactor": 0.6}},
        "smooth": {"type": "dynamic"},
        "font": {"size": 11, "color": "#555555", "align": "middle", "strokeWidth": 4, "strokeColor": "#ffffff"}
      },
      "interaction": {"hover": true, "tooltipDelay": 120, "navigationButtons": false}
    }
    """)
    stats["gap path"] = [short(n) for n in sorted(gap_nodes, key=short)]
    return net, stats


def legend_html():
    styles = {name: (colour, shape) for _, name, colour, shape in NODE_STYLES}
    icon = {
        "dot": '<span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:{c}"></span>',
        "diamond": '<span style="display:inline-block;width:10px;height:10px;transform:rotate(45deg);background:{c};margin:0 1px"></span>',
        "square": '<span style="display:inline-block;width:11px;height:11px;background:{c}"></span>',
        "triangle": '<span style="display:inline-block;width:0;height:0;border-left:7px solid transparent;border-right:7px solid transparent;border-bottom:12px solid {c}"></span>',
    }
    def row(swatch, text):
        return f'<div class="sg-row"><span class="sg-swatch">{swatch}</span><span>{text}</span></div>'

    rows = "".join(row(icon[styles[n][1]].format(c=styles[n][0]), n) for n in LEGEND_ORDER)
    line = '<svg width="34" height="10"><line x1="0" y1="5" x2="34" y2="5" stroke="{c}" stroke-width="{w}" stroke-dasharray="{d}"/></svg>'
    edges = (
        row(line.format(c=EDGE_WRITTEN, w=1.5, d=""), "written in the data")
        + row(line.format(c=EDGE_INFERRED, w=1.5, d="6 6"), "inferred by the reasoner")
        + row(line.format(c=INK, w=4, d=""), "Ben's skill-gap path")
        + row(line.format(c=INK, w=3, d="2 6"), "missing skill (query result)")
        + row('<span style="display:inline-block;width:12px;height:12px;border:2px dashed #555;border-radius:2px"></span>',
              "dashed border: type inferred")
    )
    return f"""
<div id="sg-header">
  <h1>SkillGraph</h1>
  <p>People, roles, skills and courses as an RDF knowledge graph, after OWL reasoning.
     <b>Ben</b> is a Knowledge Engineer missing <b>SPARQL</b>; <b>Intro to SPARQL</b> teaches it.
     Hover over nodes and edges for details; drag to rearrange.</p>
</div>
<div id="sg-legend">
  <div class="sg-title">Nodes</div>{rows}
  <div class="sg-title">Edges</div>{edges}
</div>
"""


PAGE_CSS = """
<style>
  body { margin: 0; font-family: Helvetica, Arial, sans-serif; color: #1a1a1a; background: #ffffff; }
  #sg-header { padding: 16px 24px 0; }
  #sg-header h1 { margin: 0 0 4px; font-size: 22px; }
  #sg-header p { margin: 0; font-size: 14px; color: #444; max-width: 900px; }
  #sg-legend { position: absolute; top: 96px; right: 16px; z-index: 10; background: rgba(255,255,255,0.94);
               border: 1px solid #ddd; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.2; }
  /* sg- prefixes: pyvis loads Bootstrap, whose .row/.title classes would override plain names */
  #sg-legend .sg-title { font-weight: bold; margin: 8px 0 4px; }
  #sg-legend .sg-title:first-child { margin-top: 0; }
  #sg-legend .sg-row { display: flex; flex-wrap: nowrap; align-items: center; gap: 8px; margin: 4px 0; }
  #sg-legend .sg-swatch { flex: 0 0 34px; width: 34px; height: 14px; display: flex; align-items: center; justify-content: center; }
  #mynetwork { border: none !important; }
  .card { border: none !important; }
  div.vis-tooltip { white-space: pre-wrap; max-width: 340px; font-family: Helvetica, Arial, sans-serif;
                    font-size: 13px; line-height: 1.35; padding: 8px 10px; border-radius: 6px;
                    background: #ffffff; border: 1px solid #ccc; box-shadow: 0 2px 8px rgba(0,0,0,0.15); }
</style>
"""


def build(output=OUTPUT):
    ontology, written, reasoned = load_graphs()
    net, stats = build_network(ontology, written, reasoned)
    html = net.generate_html()
    html = html.replace("<head>", "<head>\n<title>SkillGraph</title>", 1)
    html = html.replace("</head>", PAGE_CSS + "</head>", 1)
    html = html.replace("<body>", "<body>\n" + legend_html(), 1)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    stats["output"] = str(output.relative_to(ROOT))
    return stats


if __name__ == "__main__":
    for key, value in build().items():
        print(f"{key}: {value}")
