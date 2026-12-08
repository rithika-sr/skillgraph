"""Save a PNG screenshot of docs/skillgraph.html with headless Chromium.

One-time setup:   pip install -r requirements-dev.txt && playwright install chromium
Run (repo root):  python src/screenshot.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "docs" / "skillgraph.html"
OUTPUT = ROOT / "docs" / "skillgraph.png"

WAIT_FOR_LAYOUT = """
() => new Promise(resolve => {
    // pyvis exposes the vis-network instance as a global called `network`.
    network.once("stabilizationIterationsDone", resolve);
    setTimeout(resolve, 8000);  // already stable, or taking too long: continue anyway
})
"""


def screenshot(page_path=PAGE, output=OUTPUT):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 860}, device_scale_factor=2)
        page.goto(page_path.as_uri())
        page.wait_for_function("typeof network !== 'undefined'")
        page.evaluate(WAIT_FOR_LAYOUT)
        page.evaluate("network.fit({animation: false})")
        page.wait_for_timeout(500)
        page.screenshot(path=str(output))
        browser.close()
    return output


if __name__ == "__main__":
    print("saved", screenshot().relative_to(ROOT))
