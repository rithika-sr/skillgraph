"""Fetch a slice of ESCO from its public REST API.

Starting from a few ISCO groups, walk down to every occupation, collect the
skills each occupation lists as essential or optional, then walk up each
skill's broader skills so the hierarchy is complete.

Every API response is cached on disk, so a rerun makes no requests and the
build is reproducible from the cache.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Callable

from .config import ESCO_API, ISCO_ROOTS, RAW, USER_AGENT

ISCO = "http://data.europa.eu/esco/isco/"
BATCH = 25  # URIs per request; keeps URLs well under common length limits

Fetch = Callable[[str, dict], dict]


class HttpFetcher:
    """GET JSON from the ESCO API, with a disk cache and retries."""

    def __init__(self, cache_dir: Path, pause: float = 0.1):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.pause = pause
        self.requests = 0

    def __call__(self, path: str, params: dict) -> dict:
        """GET an ESCO API path with query params and return the parsed JSON.

        Served from the disk cache when present; otherwise fetched with up to five
        attempts (exponential back-off), counted in self.requests, and cached.
        """
        query = urllib.parse.urlencode(sorted(params.items()), doseq=True)
        url = f"{ESCO_API}/{path}?{query}"
        cached = self.cache_dir / (hashlib.sha1(url.encode()).hexdigest() + ".json")
        if cached.exists():
            return json.loads(cached.read_text())
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.load(resp)
                break
            except Exception:  # network errors and 5xx: back off and retry
                if attempt == 4:
                    raise
                time.sleep(2**attempt)
        self.requests += 1
        time.sleep(self.pause)
        cached.write_text(json.dumps(data))
        return data


def _text(value: dict | None) -> str:
    """ESCO stores text as {"en": {"literal": ...}} or {"en": "..."}."""
    if not value:
        return ""
    en = value.get("en", "")
    return en.get("literal", "") if isinstance(en, dict) else en


def _links(resource: dict, key: str) -> list[dict]:
    return resource.get("_links", {}).get(key, []) or []


def _batched(fetch: Fetch, kind: str, uris: list[str], **extra) -> dict[str, dict]:
    """Fetch many resources of one kind, BATCH at a time."""
    chunks = [uris[i : i + BATCH] for i in range(0, len(uris), BATCH)]

    def one(chunk: list[str]) -> dict:
        params = {"uris": chunk, "language": "en", **extra}
        return fetch(f"resource/{kind}", params).get("_embedded", {})

    out: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for part in pool.map(one, chunks):
            out.update(part)
    return out


def walk_isco(fetch: Fetch, roots=ISCO_ROOTS) -> tuple[dict, set[str]]:
    """Walk ISCO groups top-down. Returns the groups and the occupation URIs under them."""
    groups: dict[str, dict] = {}
    occupations: set[str] = set()
    todo = [ISCO + r for r in roots]
    while todo:
        uri = todo.pop()
        if uri in groups:
            continue
        c = fetch("resource/concept", {"uri": uri, "language": "en"})
        broader = sorted(link["uri"] for link in _links(c, "broaderConcept"))
        groups[uri] = {"label": c.get("title", ""), "code": c.get("code", ""), "broader": broader}
        todo += sorted(link["uri"] for link in _links(c, "narrowerConcept"))
        occupations |= {link["uri"] for link in _links(c, "narrowerOccupation")}
    return groups, occupations


def fetch_occupations(fetch: Fetch, uris: set[str]) -> dict[str, dict]:
    """Fetch occupations, following narrower occupations until none are new."""
    out: dict[str, dict] = {}
    requested: set[str] = set()
    todo = set(uris)
    while todo:
        requested |= todo
        for uri, o in _batched(fetch, "occupation", sorted(todo)).items():
            out[uri] = {
                "label": o.get("title", ""),
                "code": o.get("code", ""),
                "description": _text(o.get("description")),
                "alt_labels": sorted((o.get("alternativeLabel") or {}).get("en", [])),
                "isco_group": sorted(link["uri"] for link in _links(o, "broaderIscoGroup")),
                "broader_occupation": sorted(link["uri"] for link in _links(o, "broaderOccupation")),
                "essential": sorted(link["uri"] for link in _links(o, "hasEssentialSkill")),
                "optional": sorted(link["uri"] for link in _links(o, "hasOptionalSkill")),
                "narrower": sorted(link["uri"] for link in _links(o, "narrowerOccupation")),
            }
        todo = {n for o in out.values() for n in o["narrower"]} - requested
    return out


def fetch_skills(fetch: Fetch, uris: set[str]) -> dict[str, dict]:
    """Fetch skills, then their broader skills, until the hierarchy is closed."""
    out: dict[str, dict] = {}
    requested: set[str] = set()
    todo = set(uris)
    while todo:
        requested |= todo
        for uri, s in _batched(fetch, "skill", sorted(todo)).items():
            stype = _links(s, "hasSkillType")
            reuse = _links(s, "hasReuseLevel")
            out[uri] = {
                "label": s.get("title", ""),
                "description": _text(s.get("description")),
                "alt_labels": sorted((s.get("alternativeLabel") or {}).get("en", [])),
                "type": stype[0]["uri"].rsplit("/", 1)[-1] if stype else "",
                "reuse_level": reuse[0]["uri"].rsplit("/", 1)[-1] if reuse else "",
                "broader": sorted(link["uri"] for link in _links(s, "broaderSkill")),
                "groups": sorted(
                    (
                        {"uri": link["uri"], "label": link.get("title", "")}
                        for link in _links(s, "broaderHierarchyConcept")
                    ),
                    key=lambda grp: grp["uri"],
                ),
            }
        # Ask for each URI once: one the API does not return (deprecated) is not retried.
        todo = {b for s in out.values() for b in s["broader"]} - requested
    return out


def build_slice(fetch: Fetch, roots=ISCO_ROOTS) -> dict:
    """Fetch the ESCO slice under the given ISCO roots: groups, occupations and their skills.

    Returns a dict with the retrieval date, source, roots, groups, occupations,
    skills and the skill URIs occupations list but the API did not return.
    """
    groups, occ_uris = walk_isco(fetch, roots)
    occupations = fetch_occupations(fetch, occ_uris)
    skill_uris = {u for o in occupations.values() for u in o["essential"] + o["optional"]}
    skills = fetch_skills(fetch, skill_uris)
    missing = sorted(skill_uris - set(skills))
    return {
        "retrieved": date.today().isoformat(),
        "source": ESCO_API,
        "isco_roots": list(roots),
        "isco_groups": groups,
        "occupations": occupations,
        "skills": skills,
        "missing_skills": missing,
    }


def fetch_all_skills(fetch: Fetch, version: str = "v1.1.0") -> list[dict]:
    """Every ESCO skill in one version, with English labels, alternative labels and description.

    Used as the linking target for skill extraction; the TECH benchmark is
    labelled with ESCO v1.1.0 preferred labels, so that version is the default.
    The search API stops after 200 results, so this walks the skills
    hierarchy instead: from the four top concepts (skills, knowledge,
    transversal, language) down through every group to every skill, and from
    each skill to its narrower skills.
    """
    top = [f"http://data.europa.eu/esco/skill/{c}" for c in "SKTL"]
    seen_concepts: set[str] = set()
    skill_uris: set[str] = set()
    todo = set(top)
    while todo:
        seen_concepts |= todo
        found = _batched(fetch, "concept", sorted(todo), selectedVersion=version)
        nxt: set[str] = set()
        for c in found.values():
            nxt |= {link["uri"] for link in _links(c, "narrowerConcept")}
            skill_uris |= {link["uri"] for link in _links(c, "narrowerSkill")}
        todo = nxt - seen_concepts

    skills: dict[str, dict] = {}
    requested: set[str] = set()
    todo = skill_uris
    while todo:
        requested |= todo
        for uri, r in _batched(fetch, "skill", sorted(todo), selectedVersion=version).items():
            skills[uri] = {
                "uri": uri,
                "label": r.get("title", ""),
                "alt_labels": sorted((r.get("alternativeLabel") or {}).get("en", [])),
                "description": _text(r.get("description")),
            }
            skill_uris |= {link["uri"] for link in _links(r, "narrowerSkill")}
        todo = skill_uris - requested
    return sorted(skills.values(), key=lambda s: s["uri"])


def main() -> None:
    """Fetch the ESCO slice (cached) and write data/raw/esco/esco_slice.json."""
    fetcher = HttpFetcher(RAW / "esco" / "cache")
    data = build_slice(fetcher)
    out = RAW / "esco" / "esco_slice.json"
    out.write_text(json.dumps(data, indent=1, sort_keys=True))
    print(
        f"ESCO slice: {len(data['isco_groups'])} ISCO groups, {len(data['occupations'])} occupations, "
        f"{len(data['skills'])} skills ({len(data['missing_skills'])} listed but not returned); "
        f"{fetcher.requests} new API requests -> {out.relative_to(RAW.parent.parent)}"
    )


if __name__ == "__main__":
    main()
