"""Download the raw data: the ESCO slice, the O*NET database and the ESCO-O*NET crosswalk.

    python -m skillgraph.download

Everything goes to data/raw/, which git ignores. Files already there are
not downloaded again.
"""

from __future__ import annotations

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
    dest = RAW / "crosswalk" / "esco_onet_crosswalk.csv"
    _get(CROSSWALK_CSV, dest)
    return dest


def main() -> None:
    print("O*NET:")
    onet()
    print("ESCO-O*NET crosswalk:")
    crosswalk()
    print("ESCO (API, cached):")
    esco.main()


if __name__ == "__main__":
    main()
