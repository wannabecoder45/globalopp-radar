"""A bounded, persistent rotation of public employer boards.

The CSV is a directory, never evidence that a board is still responding.
Keep the scheduler independent of the clock hour and of manual full runs.
"""

import csv
import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path

import classifier
import focus

PLATFORMS = {"greenhouse", "lever", "ashby", "recruitee"}
# boards_sponsors.csv adds systems whose boards sit on their own addresses. Shared ones get a cap per run, to stay polite.
SPONSOR_PLATFORMS = PLATFORMS | {"teamtailor", "pinpoint", "personio", "bamboohr", "breezy", "smartrecruiters", "workable"}
CAPS = {"workable": 8, "smartrecruiters": 45, "bamboohr": 60, "personio": 40, "greenhouse": 40, "ashby": 25, "lever": 25}
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,70}")
EARLY = re.compile(r"\b(?:intern(?:ship)?s?|summer (?:placements?|analysts?)|placements?|working student|"
                   r"graduates?|trainee\w*|new grad|early careers?|fellow(?:ships?)?|phd|doctoral|studentship)\b", re.I)
DOMAIN = re.compile(r"\b(?:reporter|editorial|editors?|journalis\w+|news\w*|correspondent|publishing|research\w*|"
                    r"data|analyst|analytics|insights?|media|policy|communications?|verification|investigations?|"
                    r"public affairs|markets|business intelligence|trust (?:and|&) safety|information operations|"
                    r"geopolitic\w*|political risk|intelligence|fact[- ]?check\w*|OSINT|disinformation|misinformation)\b", re.I)
FOREIGN_ONLY = re.compile(r"\b(?:US[A]?|United States|Canada|LATAM|EU|European Union|APAC|Australia|India)[- ]only\b", re.I)


def candidate(title):
    """Skip unrelated titles before converting thousands of full HTML descriptions."""
    return bool(EARLY.search(title or "") or DOMAIN.search(title or "") or focus.relevant_title(title or ""))


def relevant(item):
    """Keep the wide scan selective. Specialist sources retain their normal gates."""
    title = item["title"]
    if item["category"] == "phd":
        return True  # the profile checks doctoral subjects
    if item.get("student_work_restriction") or FOREIGN_ONLY.search(item.get("location", "")):
        return False
    if item["country"] != "GB" and not (
            item["remote"] and not item["country"] or (item.get("sponsorship") or {}).get("status") == "offered"):
        return False
    if item.get("topics") or focus.REPORTING_ROLE.search(title):
        return True
    return bool(DOMAIN.search(title + " " + (item.get("team") or "")) and
                (EARLY.search(title) or item["category"] == "internship" or
                 item.get("student_hours_stated") or classifier.PT_RX.search(item["text"][:1200])))


def read_boards(path, core):
    seen = {(s.get("ats"), s.get("slug", "").casefold()) for s in core}
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            platform, slug, org = row["platform"], row["slug"], row["employer"]
            pair = platform, slug.casefold()
            if platform not in PLATFORMS or not SLUG.fullmatch(slug) or not org or pair in seen:
                continue
            seen.add(pair)
            key = f"board-{platform}-{slug.lower()}"
            yield {"kind": platform, "slug": slug, "org": org, "key": key,
                   "name": f"{org} ({platform})", "rotation": True, "priority": row["priority"] == "1"}


def sponsor_index(registers, norm):
    """Licensed sponsors' names, whole and by their opening words ('barnardos' also finds 'Barnardos Trading')."""
    exact, opening = set(), set()
    for names in registers.values():
        for name in names:
            words = name.split()
            exact.add(name)
            opening.update(" ".join(words[:n]) for n in range(2, len(words)))
    return lambda org: (lambda k: len(k) >= 4 and (k in exact or (" " in k and k in opening)))(norm(org))


def read_sponsor_boards(path, taken, licensed):
    """Boards from the wider directory whose employer is on the UK or Dutch sponsor register."""
    if not path.exists():
        return
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            platform, slug, org = row["platform"], row["slug"], row["employer"]
            key = f"board-{platform}-{slug.lower()}"
            if platform not in SPONSOR_PLATFORMS or not SLUG.fullmatch(slug) or key in taken or not licensed(org):
                continue
            taken.add(key)
            yield {"kind": platform, "slug": slug, "org": org, "key": key, "name": f"{org} ({platform})", "rotation": True,
                   "priority": False, "sponsor_board": True, "detail_limit": 5}


def sponsored_field(item):
    """A UK job in his fields at a licensed sponsor is worth keeping even without early-career or part-time wording."""
    return bool(item["country"] == "GB" and item.get("on_register") and item["category"] == "job"
                and not item.get("student_work_restriction") and DOMAIN.search(item["title"]))


class Rotation:
    def __init__(self, directory, data, core, now, limit, licensed=None, sponsor_limit=0):
        self.state_file = data / "board_state.json"
        self.now = int(now.timestamp())
        self.limit = min(max(0, int(limit)), 360)
        self.boards = list(read_boards(Path(directory), core)) if self.limit else []
        self.keys = {src["key"] for src in self.boards}
        core_keys = {f"board-{s.get('ats')}-{s.get('slug', '').lower()}" for s in core}
        self.sponsors = (list(read_sponsor_boards(Path(directory).with_name("boards_sponsors.csv"), self.keys | core_keys, licensed))
                         if licensed and sponsor_limit else [])
        self.sponsor_limit = int(sponsor_limit)
        self.keys |= {src["key"] for src in self.sponsors}
        self.status = {}
        if self.keys and self.state_file.exists():
            try:
                saved = json.loads(self.state_file.read_text())
                # Signed timestamp of last completed attempt. A negative value denotes failure.
                self.status = {k: v for k, v in saved.items() if k in self.keys and type(v) is int and abs(v) <= self.now}
            except (ValueError, AttributeError):
                pass
        self.done = set()
        self.failed = self.matched = 0

    def select(self, previous):
        # A returning employer with a live match is worth checking more often.
        # Reserve at least half the batch for the oldest unchecked boards.
        live = {it["source_key"] for it in previous.values() if it.get("source_key") in self.keys}
        def due_order(src):
            key = src["key"]
            return abs(self.status.get(key, 0)), hashlib.sha1(key.encode()).digest()
        ordered = sorted(self.boards, key=due_order)
        fast = []
        for src in ordered:
            key = src["key"]
            if key not in live and not src["priority"]:
                continue
            interval = 12 if key in live else 24
            if self.now - abs(self.status.get(key, 0)) >= interval * 3600:
                fast.append(src)
        fast.sort(key=lambda s: s["key"] not in live)
        batch = fast[:self.limit // 2]
        taken = {s["key"] for s in batch}
        batch.extend(s for s in ordered if s["key"] not in taken)
        return batch[:self.limit] + self.sponsor_batch(live, due_order)

    def sponsor_batch(self, live, due_order):
        """Licensed sponsors: boards with a live match twice a day, then the ones waiting longest, within each system's cap."""
        def order(src):
            key = src["key"]
            stale = self.now - abs(self.status.get(key, 0)) >= 12 * 3600
            return not (key in live and stale), *due_order(src)
        batch, used = [], {}
        for src in sorted(self.sponsors, key=order):
            kind = src["kind"]
            if used.get(kind, 0) >= CAPS.get(kind, 90):
                continue
            used[kind] = used.get(kind, 0) + 1
            batch.append(src)
            if len(batch) >= self.sponsor_limit:
                break
        return batch

    def record(self, src, ok, matches=0):
        key = src["key"]
        self.status[key] = self.now if ok else -self.now
        self.done.add(key)
        self.failed += int(not ok)
        self.matched += matches

    def carry(self, item, now):
        key = item.get("source_key")
        return (key in self.keys and (key not in self.done or self.status[key] < 0)
                and (item.get("checked_open_at") or "") >= (now - timedelta(days=10)).isoformat(timespec="seconds").replace("+00:00", "Z"))

    def save(self):
        if not self.boards and not self.sponsors:
            return {}
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(self.status, sort_keys=True, indent=0))
        return {"configured": len(self.boards) + len(self.sponsors), "licensed_sponsors": len(self.sponsors), "attempted": len(self.done), "failed": self.failed,
                "responded": len(self.done) - self.failed, "matched": self.matched,
                "visited": len(self.status), "last_ok": sum(v > 0 for v in self.status.values())}
