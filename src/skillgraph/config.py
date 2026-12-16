"""Paths and the slice of the real data this project uses."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"  # downloads; ignored by git
BUILD = ROOT / "data" / "build"  # generated RDF; ignored by git
ONTOLOGY = ROOT / "ontology" / "skillgraph.owl.ttl"
REAL_ONTOLOGY = ROOT / "ontology" / "skillgraph_real.owl.ttl"
REAL_SHAPES = ROOT / "ontology" / "skillgraph_real.shapes.ttl"

ESCO_API = "https://ec.europa.eu/esco/api"

# The ESCO slice: occupations under these ISCO-08 groups, plus every skill
# they need and that skill's broader skills.
#   25   Information and communications technology professionals
#   351  ICT operations and user support technicians
#   2120 Mathematicians, actuaries and statisticians
ISCO_ROOTS = ("C25", "C351", "C2120")

ONET_VERSION = "31_1"
ONET_ZIP = f"https://www.onetcenter.org/dl_files/database/db_{ONET_VERSION}_text.zip"
# O*NET 31 split "Skills" into Essential (2.A) and Transferable (2.B) skills and
# renamed "Technology Skills" to "Software Skills".
ONET_FILES = (
    "Occupation Data.txt",
    "Essential Skills.txt",
    "Transferable Skills.txt",
    "Software Skills.txt",
)

CROSSWALK_CSV = "https://esco.ec.europa.eu/system/files/2023-08/ONET_%28Occupations%29_0_updated.csv"

USER_AGENT = "skillgraph-research/1.0 (+https://github.com/rithika-sr/skillgraph)"
