"""Check the SkillGraph Explorer in headless Chromium, and optionally capture media.

  python src/check_explorer.py                 # test docs/ locally (served via Playwright, no server needed)
  python src/check_explorer.py --live          # test the live GitHub Pages site
  python src/check_explorer.py --live --media  # ...and write docs/explorer.png, docs/sparql.png, docs/demo.gif

Checks: the graph renders every node; gap analysis matches an independent SPARQL
calculation for several person/role pairs, in a valid prerequisite order; the
SPARQL console runs an example query; and the page logs no console errors.
"""

import argparse
import io
import mimetypes
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright
from rdflib import Graph

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
LIVE = "https://rithika-sr.github.io/skillgraph/"
LOCAL = "http://skillgraph.test/"
PAIRS = [("Ben", "AIEngineer"), ("Chloe", "DataScientist"), ("Ben", "KnowledgeEngineer")]

EXPECTED_GAP = """
PREFIX sg: <https://rithika-sr.github.io/skillgraph/ontology#>
SELECT ?skill WHERE {
    { sg:%(role)s sg:requiresSkill ?skill }
    UNION
    { sg:%(role)s sg:requiresSkill ?needed . ?skill sg:prerequisiteOf ?needed .
      FILTER NOT EXISTS { sg:%(person)s sg:hasSkill ?needed } }
    FILTER NOT EXISTS { sg:%(person)s sg:hasSkill ?skill }
}"""


def expected_steps(reasoned, person, role):
    return {str(r[0]).split("#")[1] for r in reasoned.query(EXPECTED_GAP % {"person": person, "role": role})}


def serve_docs(route):
    path = route.request.url[len(LOCAL):].split("#")[0].split("?")[0] or "index.html"
    file = DOCS / path
    if not file.is_file():
        return route.fulfill(status=404, body="not found")
    mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    if file.suffix == ".ttl":
        mime = "text/turtle"
    route.fulfill(status=200, body=file.read_bytes(), headers={"content-type": mime})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="test the live GitHub Pages site")
    parser.add_argument("--media", action="store_true", help="write screenshots and the demo GIF")
    args = parser.parse_args()
    base = LIVE if args.live else LOCAL
    reasoned = Graph().parse(DOCS / "data" / "skillgraph.ttl")
    failures = []

    def check(ok, message):
        print(("PASS " if ok else "FAIL ") + message)
        if not ok:
            failures.append(message)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        if not args.live:
            page.route(LOCAL + "**", serve_docs)
        page.add_init_script("localStorage.setItem('sg-theme', 'light')")

        page.goto(base + "#gap=Ben,AIEngineer")
        page.wait_for_function("window.skillgraph && window.skillgraph.ready", timeout=60000)
        settle(page)

        # 1. graph renders
        meta = page.evaluate("fetch('data/graph.json').then(r => r.json()).then(g => g.meta)")
        rendered = page.evaluate("skillgraph.cy.nodes().length")
        check(rendered == meta["nodes"], f"graph renders all {meta['nodes']} nodes (got {rendered})")
        check(page.inner_text("#stat-inferred").endswith("%"), f"header stats show {page.inner_text('#stat-inferred')} inferred")

        # 2. gap analysis for several pairs
        for person, role in PAIRS:
            result = page.evaluate(f"skillgraph.analyseGap('{person}', '{role}')")
            steps = [s["skill"] for s in result["path"]]
            want = expected_steps(reasoned, person, role)
            check(set(steps) == want, f"gap {person} -> {role}: {len(steps)} steps match SPARQL ({', '.join(steps)})")
            index = {s: i for i, s in enumerate(steps)}
            bad = [(str(a).split('#')[1], str(b).split('#')[1]) for a, b in reasoned.query(
                "PREFIX sg: <https://rithika-sr.github.io/skillgraph/ontology#> SELECT ?a ?b WHERE { ?a sg:prerequisiteOf ?b }")
                if str(a).split('#')[1] in index and str(b).split('#')[1] in index
                and index[str(a).split('#')[1]] > index[str(b).split('#')[1]]]
            check(not bad, f"gap {person} -> {role}: learning path respects every prerequisite" + (f" (violations: {bad})" if bad else ""))
            covered = {s for c in result["plan"] for s in c["covers"]}
            check(covered == set(steps), f"gap {person} -> {role}: {len(result['plan'])} recommended courses cover every step")

        # the UI path: change the selects and check the panel and highlight update
        page.select_option("#gap-person", "Chloe")
        page.select_option("#gap-role", "DataScientist")
        settle(page)
        overlaps = page.evaluate("""() => { const ns = skillgraph.cy.nodes(':visible'), bad = [];
            ns.forEach((a, i) => ns.slice(i + 1).forEach(b => {
              const p = a.position(), q = b.position();
              if (Math.abs(p.x - q.x) < 40 && Math.abs(p.y - q.y) < 40) bad.push(a.id() + '/' + b.id()); }));
            return bad; }""")
        check(not overlaps, "gap view has no overlapping nodes after quick successive changes" + (f": {overlaps}" if overlaps else ""))
        panel = page.inner_text("#gap-result")
        highlighted = page.evaluate("skillgraph.cy.nodes('.gap-missing, .gap-prereq').length")
        check("Chloe" in panel and "learning path" in panel.lower() and highlighted > 0,
              f"gap panel updates from the selects (Chloe -> Data Scientist, {highlighted} highlighted steps)")

        if args.media:
            page.select_option("#gap-person", "Ben")
            page.select_option("#gap-role", "AIEngineer")
            settle(page)
            page.screenshot(path=str(DOCS / "explorer.png"))
            print("saved docs/explorer.png")

        # 3. SPARQL console
        page.click("#tab-sparql")
        page.wait_for_function("document.querySelector('#store-status').textContent.startsWith('Loaded')", timeout=60000)
        page.click("#examples button:nth-child(3)")   # 03_skill_gap.rq
        page.wait_for_function("document.querySelectorAll('#results-wrap tbody tr').length > 0", timeout=30000)
        rows = page.evaluate("document.querySelectorAll('#results-wrap tbody tr').length")
        hidden = page.evaluate("['explorer', 'about'].every(id => getComputedStyle(document.getElementById(id)).display === 'none')")
        check(hidden, "only the active tab is visible (Explorer and About hidden on the SPARQL tab)")
        want_rows = len(list(reasoned.query((ROOT / "queries" / "03_skill_gap.rq").read_text())))
        check(rows == want_rows, f"SPARQL console runs 03_skill_gap.rq in Oxigraph: {rows} rows (rdflib: {want_rows})")
        page.click("#examples button:nth-child(8)")   # 08_esco_links.rq
        page.wait_for_function("document.querySelector('#run-status').textContent.includes('12 rows')", timeout=30000)
        check(True, "SPARQL console runs 08_esco_links.rq: 12 rows")
        if args.media:
            page.click("#examples button:nth-child(4)")
            page.wait_for_timeout(500)
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(DOCS / "sparql.png"))
            print("saved docs/sparql.png")

        # 4. dark mode and mobile layout render without errors
        page.click("#tab-explorer")
        page.click("#theme-toggle")
        page.wait_for_timeout(300)
        check(page.evaluate("document.documentElement.dataset.theme") == "dark", "dark mode toggles")
        page.click("#theme-toggle")
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True)
        mobile.on("pageerror", lambda e: errors.append("mobile: " + str(e)))
        if not args.live:
            mobile.route(LOCAL + "**", serve_docs)
        mobile.goto(base + "#gap=Dev,MLOpsEngineer")
        mobile.wait_for_function("window.skillgraph && window.skillgraph.ready", timeout=60000)
        width = mobile.evaluate("document.documentElement.scrollWidth")
        check(width <= 392, f"mobile layout fits a 390px screen (page width {width}px)")

        check(not errors, "no console errors" + (f": {errors}" if errors else ""))

        if args.media:
            record_gif(page, DOCS / "demo.gif")
        browser.close()

    if failures:
        sys.exit(f"{len(failures)} check(s) failed")
    print("all checks passed")


def settle(page):
    """Wait until the graph's layout animation has finished, then a moment for the final paint."""
    page.wait_for_function("window.skillgraph && window.skillgraph.settled", timeout=15000)
    page.wait_for_timeout(150)


def record_gif(page, output):
    """A short GIF: three gap analyses, then a click into a node's details."""
    from PIL import Image

    page.set_viewport_size({"width": 1280, "height": 760})
    frames, durations = [], []

    def grab(ms):
        png = page.screenshot(type="png", scale="css")
        frames.append(Image.open(io.BytesIO(png)).convert("RGB").resize((1120, 665), Image.LANCZOS))
        durations.append(ms)

    page.click("#clear"); settle(page); grab(1200)
    for person, role in [("Ben", "AIEngineer"), ("Chloe", "DataScientist"), ("Dev", "MLOpsEngineer")]:
        page.select_option("#gap-person", person)
        settle(page); page.select_option("#gap-role", role)
        page.wait_for_timeout(280); grab(220)   # one frame mid-animation
        settle(page); grab(2400)
    page.click("ol.path .skill-name >> nth=0"); page.wait_for_timeout(600); grab(2200)

    palette = frames[0].quantize(colors=128, method=Image.MEDIANCUT)
    frames = [f.quantize(palette=palette, dither=Image.NONE) for f in frames]
    frames[0].save(output, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    print(f"saved {output.relative_to(ROOT)} ({output.stat().st_size // 1024} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main()
