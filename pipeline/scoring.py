"""Personal fit scoring and the visa pay check.

fit: 0-100, from pipeline/profile.json (interests, subjects, skills, roles, things to avoid,
preferred countries and categories). Edit profile.json and the next run re-scores everything.

visa_pay: compares the advertised pay with the visa salary rules in sources.json
(UK Skilled Worker general and new-entrant rates; Dutch highly skilled migrant monthly rates).
Thresholds change, usually every spring: update settings.visa_rules when they do.
"""
import math
import re

from geo import region_of

# ------------------------------------------------------------------ pay parsing
CUR = {"£": "GBP", "€": "EUR", "$": "USD", "gbp": "GBP", "eur": "EUR", "usd": "USD", "cad": "CAD", "aud": "AUD", "sgd": "SGD"}
PERIOD_FACTOR = {"hour": 1950, "day": 260, "week": 52, "month": 12, "year": 1}
NUM_RX = re.compile(r"(\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s*([kK])?(?![\d])")


def parse_pay(text, default_currency=""):
    """'£45,000 - £55,000 per annum' -> {'min': 45000, 'max': 55000, 'currency': 'GBP', 'period': 'year', 'annual_min': ..., 'annual_max': ...}"""
    if not text:
        return None
    t = str(text)
    cur = default_currency
    m = re.search(r"[£€$]|\b(gbp|eur|usd|cad|aud|sgd)\b", t, re.I)
    if m:
        cur = CUR.get(m.group(0).lower(), cur)
    vals = []
    for n, k in NUM_RX.findall(t):
        raw = n.replace(",", "") if re.search(r",\d{3}", n) else n.replace(".", "") if re.search(r"\.\d{3}$", n) else n
        try:
            v = float(raw) * (1000 if k else 1)
        except ValueError:
            continue
        if v >= 5:
            vals.append(v)
    if not vals:
        return None
    lo, hi = min(vals[:2]), max(vals[:2])
    tl = t.lower()
    if re.search(r"per hour|/ ?hr\b|/ ?hour|hourly|an hour|p/h\b|\bph\b", tl):
        period = "hour"
    elif re.search(r"per day|/ ?day|daily|a day", tl):
        period = "day"
    elif re.search(r"per week|/ ?week|weekly|a week", tl):
        period = "week"
    elif re.search(r"per month|/ ?mo|monthly|a month|pcm|p/m|per maand", tl):
        period = "month"
    elif re.search(r"per (year|annum)|/ ?yr|/ ?year|annual|a year|p\.?a\.?|yearly", tl):
        period = "year"
    else:
        period = "hour" if hi < 300 else "month" if hi < 15000 else "year"
    f = PERIOD_FACTOR[period]
    return {"min": lo, "max": hi, "currency": cur, "period": period, "annual_min": lo * f, "annual_max": hi * f}


def visa_pay(item, rules):
    """Compares advertised pay with the visa salary rules. Returns {status, label, rule}, where status is one of
    meets | lower-rate | depends | below | unknown | n/a (used by the site's filter)."""
    cc = item.get("country", "")
    if item.get("category") != "job" or item.get("fellowship") or cc not in rules:   # fellowships use other visa routes
        return {"status": "n/a", "label": "", "rule": ""}
    r = rules[cc]
    pay = None
    if item.get("salary_min"):
        pay = {"annual_min": item["salary_min"], "annual_max": item.get("salary_max") or item["salary_min"], "currency": r["currency"]}
    elif item.get("salary"):
        pay = parse_pay(item["salary"], r["currency"])
    if not pay or (pay.get("currency") and pay["currency"] != r["currency"]):
        return {"status": "unknown", "label": r["unknown_label"], "rule": r["name"]}
    lo, hi = pay["annual_min"], pay["annual_max"]
    unit = ""
    if r.get("per") == "month":
        lo, hi, unit = lo / 12, hi / 12, " a month"
    sym = {"GBP": "£", "EUR": "€"}.get(r["currency"], "")
    amt = lambda t: f"{sym}{t['amount']:,.0f}{unit}"
    tiers = sorted(r["tiers"], key=lambda t: -t["amount"])
    top, lowest = tiers[0], tiers[-1]
    if lo >= top["amount"]:
        return {"status": "meets", "label": f"Pay meets the {top['name']} ({amt(top)}).", "rule": r["name"]}
    for t in tiers[1:]:
        if lo >= t["amount"]:
            label = f"Pay meets the {t['name']} ({amt(t)}) but not the {top['name']} ({amt(top)})."
            return {"status": "lower-rate", "label": (label + " " + t.get("note", "")).strip(), "rule": r["name"]}
    if hi >= lowest["amount"]:
        return {"status": "depends", "label": f"The pay range straddles {amt(lowest)}, the lowest rate, so it depends on the offer.", "rule": r["name"]}
    return {"status": "below", "label": f"Below {amt(lowest)}, the lowest visa salary rate: sponsorship is unlikely at this pay.", "rule": r["name"]}


# ------------------------------------------------------------------ personal fit
def _rx(word):
    flags = 0 if word.isupper() and len(word) <= 4 else re.I
    return re.compile(r"(?<![A-Za-z])" + re.escape(word) + r"(?![A-Za-z])", flags)


def _words(terms):
    """One pattern for whole words or phrases ('lead' matches 'Lead Analyst', not 'leadership'). Short capitals such as
    'UX', 'HR' or 'ML' match only in capitals, so 'html' or 'uxbridge' never trip them."""
    parts = []
    for t in (t.strip() for t in terms or []):
        if t:
            pat = _rx(t).pattern
            parts.append(f"(?-i:{pat})" if t.isupper() and len(t) <= 4 else pat)
    return re.compile("|".join(parts), re.I) if parts else None


def _stems(terms):
    """Word beginnings: 'biolog' matches 'biology' and 'biological', 'law' matches 'law' and 'laws' (not 'outlaw')."""
    terms = [t.strip() for t in terms or [] if t.strip()]
    return re.compile("|".join(r"(?<![A-Za-z])" + re.escape(t) for t in terms), re.I) if terms else None


GENERIC_RESEARCH_RX = re.compile(r"^\s*(senior\s+|junior\s+|graduate\s+)?research(er|\s+assistant|\s+officer|\s+technician)?s?\s*(\(.*\))?\s*$", re.I)


NEEDS_PHD_RX = re.compile(r"(hold|have|holds|completed|awarded|possess)( a| an| their)? (ph\.?d|doctora(l|te))\b|(ph\.?d|doctoral degree|doctorate)[^.]{0,40}\b(required|essential|is a must)|"
                          r"post-?doctoral (fellow|researcher|position)|within \w+ years of (completing|receiving|being awarded) (a|their|the) (ph\.?d|doctorate)", re.I)


HOLDS_PHD_TITLE_RX = re.compile(r"\bph\.?d\.?\s*(?:early career|new grad\w*|graduates?|required)|\(\s*(?:20\d\d\s+)?ph\.?d(?: new grad)?\s*\)|with ph\.?d", re.I)
NOT_PHD_TITLE_RX = re.compile(r"\b(?:faculty position|lecturer|medical specialist|sabbaticals?|co-?ordinator|beleidsadviseur|professor|"
                              r"programme manager|administrator)\b", re.I)


class Profile:
    def __init__(self, data):
        self.data = data or {}
        w = self.data.get("weights", {"interests": 4, "roles": 3, "subjects": 2, "skills": 1, "avoid": -8})
        self.terms = []
        for group, weight in w.items():
            for term in self.data.get(group, []):
                if term.strip():
                    self.terms.append((weight, term.strip(), _rx(term.strip()), group == "avoid_title"))
        self.countries = self.data.get("countries", {})
        self.categories = self.data.get("categories", {})
        self.gate = self.data.get("gate") or {}
        topics = [t for t in self.data.get("phd_topics", []) if t.strip()]
        self.phd_rx = re.compile("|".join(_rx(t).pattern for t in topics), re.I) if topics else None
        avoid = [t for t in self.data.get("phd_avoid", []) if t.strip()]
        self.phd_avoid_rx = re.compile("|".join(re.escape(t) for t in avoid), re.I) if avoid else None
        ftopics = [t for t in self.data.get("fellowship_topics", []) if t.strip()]
        self.fellow_rx = re.compile("|".join(_rx(t).pattern for t in ftopics), re.I) if ftopics else None
        favoid = [t for t in self.data.get("fellowship_avoid", []) if t.strip()]
        self.fellow_avoid_rx = re.compile("|".join(re.escape(t) for t in favoid), re.I) if favoid else None
        self.blocked = [b.lower() for b in self.data.get("blocked_orgs", []) if b.strip()]
        # titles that rule a job out whatever else they say ('Warehouse Administrator & Data Reporter (4on/4off)'):
        # avoid_title only lowers the score, so a target role in the same title could outweigh it
        self.veto_title_rx = _words(self.data.get("veto_title", []))
        # words that add to the score but never make a title match on their own ('Influencer Intern' isn't a target role)
        self.title_neutral = {t.strip().lower() for t in self.data.get("title_neutral", []) if t.strip()}
        langs = self.data.get("languages", {})
        self.speaks = {l.lower() for l in langs.get("speaks", [])}
        self.lang_ok = self.speaks | {l.lower() for l in langs.get("also_ok", [])}
        # PhDs: general funding rounds (ESRC, AHRC, DTPs) pass the topic test, and a field you don't want (law, economics,
        # film...) rules a PhD out unless its title also names one of your own topics ('Media law' stays, 'Commercial law' goes)
        self.phd_round_rx = _words(self.data.get("phd_rounds", []))
        self.phd_soft_avoid_rx = _stems(self.data.get("phd_avoid_unless_topic", []))
        # what you can realistically get: where you can work or study, and roles at your level in your profession
        r = self.data.get("reach") or {}
        self.reach = r
        self.job_countries = set(r.get("job_countries", []))
        self.phd_countries = set(r.get("phd_countries", []))
        self.phd_regions = set(r.get("phd_regions", []))
        self.remote_open_rx = re.compile(r["remote_open"], re.I) if r.get("remote_open") else None
        self.too_senior_rx = _words(r.get("too_senior", []))
        self.wrong_field_rx = _words(r.get("other_professions", []))
        self.lab_rx = _stems(r.get("lab_and_science", []))
        self.newsroom_rx = _words(r.get("newsroom_titles", []))
        self.adjacent_rx = _words(r.get("adjacent_titles", []))      # writing and comms roles that sit next to a listed profession
        self.stretch_rx = _words(r.get("stretch_titles", []))        # lead and managing roles: possible, ranked lower
        self.brand_rx = _words(self.data.get("big_brands", []))
        self.senior_rx = _words(r.get("senior_words", []))
        self.entry_rx = _words(r.get("entry_words", []))
        self.skip_orgs = [o.lower() for o in r.get("skip_orgs", []) if o.strip()]
        self.pt_roles_rx = _words(r.get("part_time_roles", []))
        self.employer_sponsored = set(r.get("employer_sponsored_countries", []))

    def reachable(self, item):
        """(keep, reason): a job or internship must be somewhere you can work (or remote work open to someone in the UK,
        or a role that needs a language you speak, such as BBC Bengali); a PhD must be in a country on your list;
        fellowships can be anywhere."""
        if not self.reach:
            return True, ""
        cat, cc = item.get("category"), item.get("country") or ""
        region = item.get("region") or region_of(cc)
        item.pop("long_shot", None)
        if cat == "fellowship":
            return True, ""
        if cat == "phd":
            if not cc or cc in self.phd_countries or region in self.phd_regions:
                return True, ""
            return False, "PhD in a country outside your list"
        own_lang = any(l.lower() in self.speaks and l.lower() != "english" for l in item.get("langs") or [])
        if own_lang or cc in self.job_countries or (not cc and not item.get("remote")):
            return True, ""
        if item.get("remote") and (not cc or cc in self.job_countries
                                   or (self.remote_open_rx and self.remote_open_rx.search(item.get("location") or ""))):
            return True, ""
        advert_only = cc in self.reach.get("advert_only_countries", []) or region in self.reach.get("advert_only_regions", [])
        if self.offers_sponsorship(item, advert_only):   # abroad, but the visa comes with the job
            return True, ""
        if cc in self.employer_sponsored and item.get("category") == "job":   # there, the employer sponsors every foreign hire
            return True, ""
        if cc in self.reach.get("long_shot_countries", []):
            item["long_shot"] = True     # kept but ranked below UK roles: without a visa in the advert, an H-1B is a lottery
            return True, ""
        if advert_only and item.get("checks"):
            return False, "US job: only an advert that offers a visa counts there (H-1B visas are drawn by lottery)"
        return False, "abroad, and nothing says the employer sponsors visas"

    @staticmethod
    def offers_sponsorship(item, advert_only=False):
        """Abroad you need the employer to sponsor you. Jobs: the advert or job board says so, the employer is on a
        government sponsor register, or it has sponsored visas before. Internships: only the advert or job board
        counts, because a sponsor licence or past visas for staff say nothing about interns."""
        checks = item.get("checks") or []
        if (item.get("sponsorship") or {}).get("status") in ("unavailable", "existing-rights", "conflicting"):
            return False                 # the advert itself rules sponsorship out, or asks for existing work rights there
        advert = item.get("intl") or any(c in ("Advert states visa sponsorship", "Job board flags the role as visa-sponsored") for c in checks)
        if item.get("category") == "internship" or advert_only:
            return bool(advert)
        return bool(advert or checks)

    def part_time_uk(self, item):
        """A UK job or internship with evidence of a potentially suitable schedule."""
        h = item.get("hours_raw") or {}
        limit = (self.data.get("student_visa") or {}).get("term_time_hours", 20)
        return ((item.get("country") or "") == "GB" and item.get("category") in ("job", "internship")
                and not item.get("student_work_restriction") and not h.get("full_time")
                and (h.get("part_time") or (h.get("per_week") is not None and h["per_week"] <= limit)))

    def is_brand(self, org):
        """A big name: the site highlights it and ranks it first."""
        return bool(org and self.brand_rx and self.brand_rx.search(org))

    def level_and_field(self, item):
        """(keep, reason): drops management and academic-staff posts, other professions (law, sales, engineering,
        design, finance) and lab science jobs. A newsroom word in the title (reporter, journalist, producer...) wins,
        so 'Legal Affairs Correspondent' stays while 'Legal Editor' goes."""
        cat, title = item.get("category"), item.get("title", "")
        if cat not in ("job", "internship") or not self.reach:
            return True, ""
        if cat == "job" and self.too_senior_rx and self.too_senior_rx.search(title):
            return False, "too senior (management or academic staff post)"
        if cat == "internship" and re.search(r"\bph\.?d\b", title, re.I):
            return False, "for current PhD students only"
        newsroom = bool(self.newsroom_rx and self.newsroom_rx.search(title)) or bool(self.adjacent_rx and self.adjacent_rx.search(title))
        generic = bool(GENERIC_RESEARCH_RX.match(title))      # 'Research Assistant' alone: the advert says which lab
        if generic and not newsroom and self.lab_rx and self.lab_rx.search((item.get("text") or item.get("summary") or "")[:500]):
            return False, "lab or science job outside your field"
        if not newsroom and self.wrong_field_rx and self.wrong_field_rx.search(title):
            return False, "a different profession (law, sales, engineering, design, finance)"
        if not newsroom and self.lab_rx and (self.lab_rx.search(title) or self.lab_rx.search(item.get("org") or "")):
            return False, "lab or science job outside your field"
        org = (item.get("org") or "").lower()
        if org and any(o in org for o in self.skip_orgs):
            return False, "employer outside your field (trading firms and similar)"
        return True, ""

    def relevant(self, item, score=None, title_hit=None):
        """The gate: (keep, reason). Only applies when the profile has a 'gate' section."""
        if not self.gate or not self.terms:
            return True, ""
        org = (item.get("org") or "").lower()
        if org and any(b in org for b in self.blocked):
            return False, "blocked advertiser (course seller)"
        if item.get("spam"):
            return False, "training-course advert, not a job"
        if self.veto_title_rx and self.veto_title_rx.search(item.get("title", "")):
            return False, "title ruled out (veto_title: warehouse or shift work)"   # its own reason: never kept as a targeted lead
        if self.lang_ok:
            if item.get("advert_lang", "en") != "en":
                return False, "advert not in English"
            missing = [l for l in item.get("langs") or [] if l.lower() not in self.lang_ok]
            if missing:
                return False, "needs a language you don't speak"
        for check in (self.reachable, self.level_and_field):
            keep, why = check(item)
            if not keep:
                return False, why
        if score is None or title_hit is None:
            score, _, title_hit = self.match(item)
        head = item.get("title", "") + " " + (item.get("text") or item.get("summary") or "")[:600]
        if item.get("category") == "phd":
            if HOLDS_PHD_TITLE_RX.search(item.get("title", "")):
                return False, "needs a PhD you don't have yet"
            if NOT_PHD_TITLE_RX.search(item.get("title", "")):
                return False, "a staff post on a PhD site"
            if not item.get("general_scholarship"):
                title = item.get("title", "")
                bare = self.phd_round_rx.sub(" ", title) if self.phd_round_rx else title
                core_in_title = bool(self.phd_rx and self.phd_rx.search(bare))
                is_round = bool(self.phd_round_rx and self.phd_round_rx.search(title))
                if self.phd_rx and not is_round and not self.phd_rx.search(head[:len(title) + 600]):
                    return False, "PhD topic outside your fields"
                if self.phd_rx and not is_round and not core_in_title \
                        and len({m.lower() for m in self.phd_rx.findall(head)}) < 2:
                    return False, "PhD topic outside your fields"      # one passing word ('online', 'communication') isn't a topic
                if self.phd_avoid_rx and self.phd_avoid_rx.search(title):
                    return False, "PhD topic outside your fields"
                if self.phd_soft_avoid_rx and not core_in_title and self.phd_soft_avoid_rx.search(title):
                    return False, "PhD topic outside your fields"
            if score is not None and score < self.gate.get("phd_min_score", self.gate.get("min_score", 0)):
                return False, "weak match for your profile"
            return True, ""
        elif item.get("category") == "fellowship":
            if NEEDS_PHD_RX.search((item.get("text") or item.get("summary") or "")[:2500]):
                return False, "needs a PhD you don't have yet"
            if self.fellow_rx and not self.fellow_rx.search(head):
                return False, "fellowship outside your fields"
            if self.fellow_avoid_rx and self.fellow_avoid_rx.search(item.get("title", "")):
                return False, "fellowship outside your fields"
        elif not title_hit and not (self.part_time_uk(item) and self.pt_roles_rx and self.pt_roles_rx.search(item.get("title", ""))):
            return False, "job title doesn't match your profile"
        floor = self.gate.get("min_score", 0)
        if self.part_time_uk(item):               # part-time work you can do now: a wider set of titles, a lower bar
            floor = min(floor, self.gate.get("part_time_min_score", 15))
        if score is not None and score < floor:
            return False, "weak match for your profile"
        return True, ""

    def hours_check(self, item):
        """Student visa work-hour check for internships (and part-time roles): does the stated workload fit the
        term-time limit? Settings in profile.json 'student_visa'."""
        if item.get("category") in {"phd", "fellowship"}:
            return None
        sv = self.data.get("student_visa") or {}
        limit = sv.get("term_time_hours", 20)
        h = item.get("hours_raw") or {}
        if not (item.get("category") == "internship" or h.get("part_time") or h.get("days")
                or (h.get("per_week") is not None and h["per_week"] <= limit)):
            return None
        ends = sv.get("course_ends", "")
        after = f" or after your course ends ({ends})" if ends else " or after your course ends"
        pw = h.get("per_week")
        if h.get("days"):
            days = "1 day" if h["days"] == 1 else f"{h['days']} days"
            return {"status": "check", "h": None, "label": f"{days} a week: confirm the contracted weekly hours"}
        if h.get("minimum") and pw <= limit and not h.get("full_time"):
            return {"status": "check", "h": None, "label": f"At least {pw:g} hours a week: confirm the maximum"}
        if pw is not None and pw <= limit and not h.get("full_time"):
            return {"status": "fits", "h": pw, "label": f"{pw:g} hours a week stated. Term-time limit: {limit}."}
        if pw is not None or h.get("full_time"):
            what = "Full-time" if h.get("full_time") else f"{pw:g} hours a week"
            return {"status": "full", "h": pw, "label": f"{what}: over the {limit}-hour term-time limit, so only in official vacations{after}. On a taught master's, summer usually counts as study time"}
        if h.get("part_time"):
            return {"status": "check", "h": None, "label": f"Part-time, hours not given: ask whether it can stay within {limit} hours a week"}
        return {"status": "unknown", "h": None, "label": f"Hours not stated: your Student visa allows up to {limit} hours a week in term time"}

    def score(self, item):
        s, hits, _ = self.match(item)
        return s, hits

    def match(self, item):
        """(score 0-100, matched terms, whether a positive term is in the title)."""
        if not self.terms:
            return None, [], True
        title, text = item.get("title", ""), (item.get("text") or item.get("summary") or "")[:4000]
        raw, hits, title_hit = 0, [], False
        for weight, term, rx, title_only in self.terms:
            in_title = bool(rx.search(title))
            if in_title or (not title_only and rx.search(text)):
                raw += weight * (2 if in_title else 1)
                if weight > 0:
                    hits.append(term)
                    title_hit = title_hit or (in_title and term.lower() not in self.title_neutral)
        s = 100 * (1 - math.exp(-max(raw, 0) / 18))
        s += self.categories.get(item.get("category", ""), 0)
        cc = item.get("country", "")
        if cc in self.countries:
            s += self.countries[cc]
        elif cc and not item.get("remote"):          # a known location outside your preferred countries
            s += self.countries.get("elsewhere", 0)
        if item.get("remote"):
            s += self.countries.get("Remote", 0)
        s += {"Verified": 12, "Likely": 6}.get(item.get("badge"), 0)   # international students first
        if item.get("intl"):
            s += 8
        own = [l for l in item.get("langs") or [] if l.lower() in self.speaks and l.lower() != "english"]
        if own:                     # a role that needs a language you speak (BBC Bengali)
            s += 10
            hits = own + hits
        if (item.get("visa_pay") or {}).get("status") == "below":
            s -= 12
        if self.senior_rx and item.get("category") == "job" and self.senior_rx.search(title) \
                and not ((self.newsroom_rx and self.newsroom_rx.search(title)) or re.search(r"\beditors?\b", title, re.I)):
            s -= self.reach.get("senior_penalty", 0)          # 'Senior Policy Manager' is a stretch; 'Senior Reporter' fits 7 years in newsrooms
        if self.stretch_rx and item.get("category") == "job" and self.stretch_rx.search(title):
            s -= self.reach.get("stretch_penalty", 0)         # 'Lead Producer', 'Managing Editor': a stretch, so lower down
        if self.entry_rx and self.entry_rx.search(title):
            s += self.reach.get("entry_bonus", 0)             # junior, assistant, trainee, graduate roles first
        if item.get("brand"):
            s += self.data.get("brand_bonus", 0)              # big names first
        if item.get("grad_only"):
            s -= 6                                            # says it won't sponsor: fine on the Graduate visa, after sponsored roles
        if self.reach and self.part_time_uk(item):
            s += self.reach.get("part_time_bonus", 0)         # work you can take now, within the Student visa hours
        if s > 60:                 # past 60, points count for less and less, so good and excellent matches stay apart
            s = 60 + 40 * (1 - math.exp(-(s - 60) / 45))
        if not title_hit:          # a strong match needs something relevant in the title itself
            s = min(s, 55)
        if raw <= 0:
            s = min(s, 15)
        return int(max(0, min(100, round(s)))), hits[:6], title_hit
