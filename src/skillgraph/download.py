"""Download the raw data: the ESCO slice, the O*NET database, the ESCO-O*NET crosswalk,
every ESCO v1.1.0 skill (the linking target) and the TECH skill-extraction benchmark.

    python -m skillgraph.download

Everything goes to data/raw/, which git ignores. Files already there are
not downloaded again.
"""

from __future__ import annotations

import json
import urllib.request
import zipfile
from pathlib import Path

from . import esco
from .config import CROSSWALK_CSV, ONET_FILES, ONET_VERSION, ONET_ZIP, RAW, USER_AGENT


def _get(url: str, dest: Path) -> None:
    if dest.exists():
        print(f"  have {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp:
        dest.write_bytes(resp.read())
    print(f"  got  {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)")


def onet() -> Path:
    """O*NET database (text format), keeping only the files this project reads."""
    zip_path = RAW / "onet" / f"db_{ONET_VERSION}_text.zip"
    _get(ONET_ZIP, zip_path)
    out = RAW / "onet" / ONET_VERSION
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if Path(name).name in ONET_FILES and not (out / Path(name).name).exists():
                out.mkdir(parents=True, exist_ok=True)
                (out / Path(name).name).write_bytes(z.read(name))
    return out


def crosswalk() -> Path:
    """Download the ESCO-O*NET crosswalk CSV unless already present; return its path."""
    dest = RAW / "crosswalk" / "esco_onet_crosswalk.csv"
    _get(CROSSWALK_CSV, dest)
    return dest


BENCHMARK = "https://raw.githubusercontent.com/jensjorisdecorte/Skill-Extraction-benchmark/main/data/"
BENCHMARK_FILES = ("tech_validation_annotations.csv", "tech_test_annotations.csv", "skills_en_label.txt")


def benchmark() -> None:
    """TECH (Decorte et al., 2022; CC BY 4.0): job-ad sentences labelled with ESCO skills."""
    for name in BENCHMARK_FILES:
        _get(BENCHMARK + name, RAW / "benchmark" / name)


def esco_all_skills() -> None:
    """Fetch every ESCO v1.1.0 skill through the cached API and save it as JSON, unless already present."""
    dest = RAW / "esco" / "esco_skills_v1.1.0.json"
    if dest.exists():
        print(f"  have {dest.name}")
        return
    skills = esco.fetch_all_skills(esco.HttpFetcher(RAW / "esco" / "cache"))
    dest.write_text(json.dumps(skills, indent=0))
    print(f"  got  {dest.name} ({len(skills):,} skills)")


def main() -> None:
    """Download all raw data into data/raw/, skipping files already there."""
    print("O*NET:")
    onet()
    print("ESCO-O*NET crosswalk:")
    crosswalk()
    print("ESCO (API, cached):")
    esco.main()
    print("ESCO v1.1.0, every skill (API, cached; about 600 requests the first time):")
    esco_all_skills()
    print("TECH skill-extraction benchmark:")
    benchmark()


if __name__ == "__main__":
    main()
