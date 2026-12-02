"""Rotating direct public ATS boards; directory is CC BY 4.0, not live evidence."""
import csv
import io
import json
import re
import time
from pathlib import Path
import requests

DIRECTORY = "https://raw.githubusercontent.com/storesignalhq/ats-job-boards/main/boards.csv"
ATTRIBUTION = "https://github.com/storesignalhq/ats-job-boards"
LIMIT = 250
SECONDS = 650
SUPPORTED = {"greenhouse", "lever", "ashby", "workable", "recruitee", "smartrecruiters"}
MEDIA = re.compile(r"\b(news|media|journal|press|publishing|publisher|magazine|broadcast|research|institute|policy|think tank|university|economics|intelligence|analytics|data|fact check|financial|investigat)\w*\b", re.I)

def parse_directory(raw, fixed, sponsor_names, normalise_org):
    out = {}
    for row in csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))):
        kind = (row.get("ats") or "").strip().lower()
        slug = (row.get("slug") or "").strip()
        if kind not in SUPPORTED or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", slug):
            continue
        key = kind + "-" + slug
        if key.lower() in fixed:
            continue
        name = (row.get("company_name") or "").strip() or slug
        try:
            size = int(row.get("open_jobs") or 0)
        except ValueError:
            size = 0
        priority = (5 if MEDIA.search(name) else 0) + (3 if normalise_org(name) in sponsor_names else 0)
        out[key.lower()] = {"name": name, "org": name, "kind": kind, "slug": slug,
                          "key": "bulk-" + key, "priority": priority, "size": size}
    return sorted(out.values(), key=lambda r: (-r["priority"], -min(r["size"], 200), r["key"].lower()))

def read_json(path, fallback):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback

def scan(data, session, fixed, registers, norm_org, fetchers, keep, health, now_iso):
    state_path = data / "bulk-board-state.json"
    report_path = data / "bulk-board-summary.json"
    state = read_json(state_path, {})
    previous = state.get("boards", {})
    cache = data / ".bulk-directory-cache.csv"
    # Do not store the source CSV in public data. Refresh in runner cache or fetch once.
    try:
        response = session.get(DIRECTORY, timeout=30)
        response.raise_for_status()
        raw = response.text
        if len(raw) > 15_000_000:
            raise ValueError("directory exceeds size limit")
        names = set().union(*(v or set() for v in registers.values()))
        sources = parse_directory(raw, fixed, names, norm_org)
        if len(sources) < 1000:
            raise ValueError("directory contains fewer than 1000 supported distinct boards")
    except Exception as exc:
        health("Bulk ATS directory", "directory", False, 0, exc, url=ATTRIBUTION)
        return set()
    # Unchecked sources first, then oldest checked. Keep named media/sponsor employers ahead.
    sources.sort(key=lambda x: (bool(previous.get(x["key"], {}).get("at")),
                              previous.get(x["key"], {}).get("at", ""),
                              -x["priority"], -min(x["size"], 200), x["key"].lower()))
    attempted = successful = matches = 0
    complete = set()
    paused = set()
    started = time.monotonic()
    for src in sources:
        if attempted >= LIMIT or time.monotonic() - started > SECONDS:
            break
        if src["kind"] in paused:
            continue
        time.sleep(1.05)
        key = src["key"]
        attempted += 1
        try:
            _, rows = fetchers[src["kind"]](src)
            n = keep(src, rows)
            successful += 1
            matches += n
            complete.add(key)
            previous[key] = {"at":now_iso,"ok":True,"raw":len(rows),"matches":n}
        except requests.exceptions.ProxyError:
            previous[key] = {"at":now_iso,"ok":False,"error":"network blocked"}
            break
        except Exception as exc:
            msg = str(exc)
            if "429" in msg or getattr(getattr(exc,"response",None),"status_code",0) == 429:
                paused.add(src["kind"])
            previous[key] = {"at":now_iso,"ok":False,"error":msg[:120]}
    current = {x["key"] for x in sources}
    previous = {k:v for k,v in previous.items() if k in current}
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({"boards":previous}, separators=(",",":")))
    summary = {"generated_at":now_iso,"directory":ATTRIBUTION,"license":"CC BY 4.0",
               "candidates":len(sources),"checked_distinct":len(previous),
               "reachable":sum(bool(v.get("ok")) for v in previous.values()),
               "with_matches":sum(bool(v.get("ok") and v.get("matches")) for v in previous.values()),
               "attempted_this_run":attempted,"successful_this_run":successful,"matches_this_run":matches,
               "paused_platforms":sorted(paused),"target_per_run":LIMIT,
               "by_platform":{k:sum(x["kind"]==k for x in sources) for k in sorted(SUPPORTED)}}
    report_path.write_text(json.dumps(summary, indent=1))
    health("Bulk direct employer boards", "directory", True, successful,
           f"{attempted} attempted; {matches} matching adverts; {len(previous)} distinct checked", url=ATTRIBUTION)
    return complete
