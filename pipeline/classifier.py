"""Deterministic classifier: category, field, sponsorship/funding badge, salary and the
sentences that justify the badge. No models, no network: pure regex and rules, so every
decision can be traced to a phrase in the advert."""
import re

BADGES = ("Verified", "Likely", "Check Description")
FIELDS = ["Software & AI", "Data & Journalism", "Finance & Econ", "Policy & Think Tanks",
          "Biotech & Healthcare", "Academia & PhDs", "Design & Product"]

# ---------------------------------------------------------------- signal phrases
SPONSOR_POS = [
    r"visa sponsorship", r"sponsorship (is )?available", r"(we|will|can|able to) (offer |provide )?(visa )?sponsor(ship)?\b",
    r"skilled worker (visa|route|sponsorship)", r"\bh-?1b\b", r"eu blue card", r"blue card",
    r"work permit (support|assistance|sponsorship)", r"certificate of sponsorship", r"highly skilled migrant", r"kennismigrant",
    r"immigration (support|assistance)", r"visa support", r"sponsor (your |a )?visa",
]
SPONSOR_NEG = [
    r"(no|not able to|unable to|cannot|can't|can not|will not|won't|do not|don't|does not|doesn't|are not able to) (offer |provide )?(visa |immigration )?sponsor",
    r"sponsorship (is )?not (available|offered|provided|possible)", r"without (the need for )?(current or future )?(visa )?sponsorship",
    r"must (already )?have (the |an )?(existing |current |full )?right to work", r"must be (legally )?authori[sz]ed to work",
    r"(us|u\.s\.) citizenship (is )?required", r"citizenship (is )?required", r"must be a (us|u\.s\.|uk|british) citizen",
    r"(active |current )?security clearance (is )?required", r"eligible to work in the [a-z .]+ without (visa )?sponsorship",
    r"sponsorship (cannot|can't|can not|will not|won't) be (offered|provided|given|considered)", r"\bno (visa )?sponsorship",
    r"not (in a position|able) to (offer|provide|support) (visa |any )?sponsorship", r"we do not (offer )?sponsor",
    r"(candidates|applicants) (who|that) (will )?require (visa )?sponsorship (will not|won't|cannot|can't) be considered",
    r"unable to consider (candidates|applicants) (who|that) require (visa )?sponsorship", r"right to work in the uk (is )?(required|essential)",
]
FUNDING_STRONG = [
    r"fully[- ]funded", r"\bstipend\b", r"tuition (fee )?waiver", r"(tuition )?fees? (are |will be )?(covered|paid|waived)",
    r"marie (sk[lł]odowska-)?curie", r"\bmsca\b", r"salary scale", r"(gross )?(monthly )?salary of", r"employment contract",
    r"\bsalaried\b", r"tax[- ]free", r"[£€$]\s?\d{1,3}(,\d{3})+\s*(per (annum|year|month)|a year|a month|p\.?a\.?)",
]
FUNDING_WEAK = [
    r"\bfunded\b", r"studentship", r"scholarship", r"\bbursary\b", r"\bfellowship\b", r"\bukri\b", r"\besrc\b", r"\bepsrc\b",
    r"\bahrc\b", r"\bbbsrc\b", r"\bnerc\b", r"\bmrc\b", r"\bdfg\b", r"\berc\b", r"\bnwo\b", r"doctoral (training|landscape)",
    r"\bdtp\b", r"\bcdt\b",
]
FUNDING_NEG = [
    r"self[- ]funded", r"\bno funding\b", r"\bunfunded\b", r"funding is not available", r"applicants must (secure|provide) (their own )?funding",
    r"(uk|home)(/eu)? (students|applicants|nationals|candidates) only", r"home fee (status )?(students|applicants)? ?only",
    r"only (open|available) to (uk|home)", r"eligible for home fees? only",
]

POS_RX = re.compile("|".join(SPONSOR_POS), re.I)
NEG_RX = re.compile("|".join(SPONSOR_NEG), re.I)
FUND_STRONG_RX = re.compile("|".join(FUNDING_STRONG), re.I)
FUND_WEAK_RX = re.compile("|".join(FUNDING_WEAK), re.I)
FUND_NEG_RX = re.compile("|".join(FUNDING_NEG), re.I)

# ---------------------------------------------------------------- categories and fields
INTERN_RX = re.compile(r"\b(intern|interns|internship|internships|placement year|industrial placement|summer analyst|"
                       r"work experience|co-?op|apprentice(ship)?|working student|werkstudent)\b", re.I)
INTL_RX = re.compile(r"international (students?|applicants?|candidates?) (are |is )?(welcome|eligible|encouraged|can apply|may apply)|"
                     r"open to (all|international) (students?|applicants?|nationalities)|regardless of nationality|any nationality|"
                     r"(available|open) to (both )?(home|uk) and international|home (and|&) international (students?|applicants?|fees?)|"
                     r"(covers|including|includes) (the )?international (tuition )?fees?|overseas (students?|applicants?) (are )?(welcome|eligible)", re.I)
PHD_RX = re.compile(r"\bph\.?d\b|doctoral|doctorate|studentship|promovend|doktorand|research student", re.I)
FELLOW_RX = re.compile(r"\bfellowship\b", re.I)

FIELD_RULES = [
    ("Academia & PhDs", r"\bph\.?d\b|doctoral|studentship|postdoc|post-doctoral|lecturer|professor|research associate|research fellow"),
    ("Data & Journalism", r"journalis|reporter|editor\b|editorial|newsroom|correspondent|data vis|visuali[sz]ation|graphics|"
                          r"data analyst|analytics|insights|fact[- ]check|osint|investigat|content|communications|\bpr\b|media"),
    ("Biotech & Healthcare", r"biolog|biotech|clinical|health|pharma|chemist|genom|protein|drug|medical|laboratory|wet lab|life science|neuro"),
    ("Finance & Econ", r"financ|accountant|accounting|econom|trading|trader|quant|investment|banking|treasury|\btax\b|audit|actuar|credit|risk analyst|fp&a"),
    ("Policy & Think Tanks", r"policy|public affairs|government|regulat|legal|counsel|advocacy|campaign|public sector|think tank|trust & safety|geopolit"),
    ("Design & Product", r"design|\bux\b|\bui\b|product manag|product lead|product owner|user research|brand|marketing|creative"),
    ("Software & AI", r"engineer|software|developer|machine learning|\bml\b|\bai\b|artificial intelligence|data scien|infrastructure|"
                      r"security|devops|sre|backend|frontend|full[- ]stack|platform|research scientist|llm"),
]
FIELD_RX = [(f, re.compile(rx, re.I)) for f, rx in FIELD_RULES]

SALARY_RX = re.compile(
    r"(?:(?:USD|GBP|EUR|CAD|AUD|SGD)\s?|[$£€])\s?\d{1,3}(?:[,.]\d{3})*(?:\.\d+)?\s?[kK]?"
    r"(?:\s?(?:-|–|—|to)\s?(?:(?:USD|GBP|EUR|CAD|AUD|SGD)\s?|[$£€])?\s?\d{1,3}(?:[,.]\d{3})*(?:\.\d+)?\s?[kK]?)?"
    r"(?:\s?(?:per|a|/)\s?(?:year|annum|yr|month|hour|hr))?", re.I)


ACADEMIC_JOB_RX = re.compile(r"postdoc|post-doctoral|lecturer|professor|assistant|associate|researcher|engineer|"
                             r"manager|officer|technician|coordinator|director|head of|analyst|scientist", re.I)


def category_of(title, default="job"):
    t = title or ""
    if INTERN_RX.search(t):
        return "internship"
    if PHD_RX.search(t):
        return "phd"
    if default == "phd" and not ACADEMIC_JOB_RX.search(t):   # PhD sites also list staff jobs
        return "phd"
    return "job"


def is_fellowship(title):
    return bool(FELLOW_RX.search(title or "")) and not re.search(r"\bresearch fellow\b|\bteaching fellow\b", title or "", re.I)


def field_of(title, text="", default=""):
    t = title or ""
    for f, rx in FIELD_RX:
        if rx.search(t):
            return f
    for f, rx in FIELD_RX:
        if rx.search((text or "")[:1500]):
            return f
    return default or "Software & AI"


THRESHOLD_CTX = re.compile(r"going rate|threshold|minimum (?:salary|pay)|salary requirement|skilled worker|visa|sponsor", re.I)


def salary_of(text):
    """First pay figure that looks like a salary or stipend (ignores small amounts like '$5 credit', and figures
    quoted as a visa rule in the same sentence, such as 'the Skilled Worker threshold of £41,700')."""
    for m in SALARY_RX.finditer(text or ""):
        before = re.split(r"[.;!?]\s|\n", (text or "")[max(0, m.start() - 160):m.start()])[-1]
        if THRESHOLD_CTX.search(before):
            continue
        s = re.sub(r"\s+", " ", m.group(0)).strip(" -–")
        digits = re.sub(r"[^\d]", "", s.split("-")[0].split("–")[0].split("to")[0])
        has_k = bool(re.search(r"\d\s?[kK]\b", s))
        if not digits:
            continue
        n = int(digits) * (1000 if has_k else 1)
        if n >= 1000 or re.search(r"hour|hr", s, re.I):
            return s[:60]
    return ""


def sentences_with(text, rx, limit=2):
    """Up to `limit` short sentences containing a match, for the 'why this badge' clauses."""
    out = []
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        if rx.search(sent):
            s = sent.strip()
            out.append(s if len(s) <= 260 else s[:257] + "…")
            if len(out) >= limit:
                break
    return out


def classify(item, source):
    """Fill category, field, badge, signals, clauses, salary. Returns (keep, reason)."""
    title, text = item["title"], item.get("text", "")
    blob = f"{title}\n{text}"
    item["category"] = category_of(title, source.get("category", "job"))
    item["fellowship"] = is_fellowship(title)
    # the organisation's own name must not decide the field ("Financial Times Data Journalist")
    org = item.get("org") or ""
    title_wo_org = re.sub(re.escape(org), " ", title, flags=re.I) if len(org) > 2 else title
    item["field"] = "Academia & PhDs" if item["category"] == "phd" else field_of(title_wo_org, text, source.get("field"))
    item["salary"] = item.get("salary") or salary_of(text)
    signals, clauses = [], []

    if item["category"] == "phd":
        neg = FUND_NEG_RX.search(blob)
        if neg and not re.search(r"fully[- ]funded", blob, re.I):
            return False, "self-funded or home students only"
        if neg:   # 'fully funded, UK students only'
            return False, "home students only"
        if INTL_RX.search(blob):
            item["intl"] = True
            signals.append("Open to international students")
        # Funding is "confirmed" only when at least two independent checks agree.
        checks = []
        if FUND_STRONG_RX.search(blob):
            checks.append("Advert states the PhD is funded")
            clauses = sentences_with(text or title, FUND_STRONG_RX)
        if source.get("salaried"):
            checks.append("Country pays PhD candidates a salary")
        elif FUND_WEAK_RX.search(blob):
            checks.append("Funder or studentship named")
            clauses = clauses or sentences_with(text or title, FUND_WEAK_RX)
        if item.get("salary") or re.search(r"stipend[^.]{0,60}[£€$]\s?\d", blob, re.I):
            checks.append("Stipend or salary amount given")
        item["checks"] = checks
        item["badge"] = "Verified" if len(checks) >= 2 else "Likely" if checks else "Check Description"
        signals = checks + signals
    else:
        if NEG_RX.search(blob):
            item["badge"] = "No sponsorship"
            item["signals"] = ["Advert rules out sponsorship"]
            item["clauses"] = sentences_with(text, NEG_RX)
            return False, "advert rules out sponsorship"
        # Sponsorship is "confirmed" only when at least two independent checks agree and nothing contradicts them
        # (an advert that rules sponsorship out is dropped above; pay below the visa threshold is checked in settle()).
        checks = []
        if POS_RX.search(blob):
            checks.append("Advert states visa sponsorship")
            clauses = sentences_with(text or title, POS_RX)
        if item.get("on_register"):
            checks.append(item.get("register_label") or "On a government sponsor register")
        if item.get("visa_feed"):
            checks.append("Job board flags the role as visa-sponsored")
        if source.get("sponsor_history"):
            checks.append("Employer has sponsored visas before")
        item["checks"] = checks
        item["badge"] = "Verified" if len(checks) >= 2 else "Likely" if checks else "Check Description"
        signals = checks + signals
    if item.get("remote"):
        signals.append("Remote")
    item["signals"] = signals
    item["clauses"] = clauses
    return True, ""


def settle(item):
    """Final check once pay is known: advertised pay below the visa threshold contradicts sponsorship."""
    if item.get("category") != "phd" and item.get("badge") == "Verified" and (item.get("visa_pay") or {}).get("status") == "below":
        item["badge"] = "Likely"
        item["signals"] = item.get("signals", []) + ["Pay is below the visa threshold, so sponsorship can't be confirmed"]
