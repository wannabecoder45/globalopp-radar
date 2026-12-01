"""Personal fit scoring and the visa pay check.

fit: 0-100, from pipeline/profile.json (interests, subjects, skills, roles, things to avoid,
preferred countries and categories). Edit profile.json and the next run re-scores everything.

visa_pay: compares the advertised pay with the visa salary rules in sources.json
(UK Skilled Worker general and new-entrant rates; Dutch highly skilled migrant monthly rates).
Thresholds change, usually every spring: update settings.visa_rules when they do.
"""
import math
import re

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


class Profile:
    def __init__(self, data):
        self.data = data or {}
        w = self.data.get("weights", {"interests": 4, "roles": 3, "subjects": 2, "skills": 1, "avoid": -8})
        self.terms = []
        for group, weight in w.items():
            for term in self.data.get(group, []):
                if term.strip():
                    self.terms.append((weight, term.strip(), _rx(term.strip())))
        self.countries = self.data.get("countries", {})
        self.categories = self.data.get("categories", {})

    def score(self, item):
        if not self.terms:
            return None, []
        title, text = item.get("title", ""), (item.get("text") or item.get("summary") or "")[:4000]
        raw, hits, title_hit = 0, [], False
        for weight, term, rx in self.terms:
            in_title = bool(rx.search(title))
            if in_title or rx.search(text):
                raw += weight * (2 if in_title else 1)
                if weight > 0:
                    hits.append(term)
                    title_hit = title_hit or in_title
        s = 100 * (1 - math.exp(-max(raw, 0) / 18))
        s += self.categories.get(item.get("category", ""), 0)
        cc = item.get("country", "")
        if cc in self.countries:
            s += self.countries[cc]
        elif cc and not item.get("remote"):          # a known location outside your preferred countries
            s += self.countries.get("elsewhere", 0)
        if item.get("remote"):
            s += self.countries.get("Remote", 0)
        s += {"Verified": 4, "Likely": 2}.get(item.get("badge"), 0)
        if (item.get("visa_pay") or {}).get("status") == "below":
            s -= 12
        if not title_hit:          # a strong match needs something relevant in the title itself
            s = min(s, 55)
        if raw <= 0:
            s = min(s, 15)
        return int(max(0, min(100, round(s)))), hits[:6]
