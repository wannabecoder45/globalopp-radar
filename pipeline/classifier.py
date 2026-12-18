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
SPONSOR_NEG = [          # the employer refuses sponsorship outright
    r"(no|not able to|unable to|cannot|can't|can not|will not|won't|do not|don't|does not|doesn't|are not able to) (offer |provide )?(visa |immigration )?sponsor",
    r"sponsorship (is )?not (available|offered|provided|possible)", r"without (the need for )?(current or future )?(visa )?sponsorship",
    r"(us|u\.s\.) citizenship (is )?required", r"citizenship (is )?required", r"must be a (us|u\.s\.|uk|british) citizen",
    r"(active |current )?security clearance (is )?required", r"eligible to work in the [a-z .]+ without (visa )?sponsorship",
    r"sponsorship (cannot|can't|can not|will not|won't) be (offered|provided|given|considered)", r"\bno (visa )?sponsorship",
    r"not (in a position|able) to (offer|provide|support) (visa |any )?sponsorship", r"we do not (offer )?sponsor",
    r"(candidates|applicants) (who|that) (will )?require (visa )?sponsorship (will not|won't|cannot|can't) be considered",
    r"(does not qualify|doesn't qualify|not eligible|ineligible) for (?:[\w-]+ ){0,6}(?:visa )?sponsorship",
    r"\b(?:visa )?sponsorship(?: available)?\s*[:?]\s*(?:no\b(?!\s+(?:restrictions|limits|conditions)\b)|not (?:available|offered|provided)\b)",
    r"unable to consider (candidates|applicants) (who|that) require (visa )?sponsorship",
]
RIGHT_TO_WORK = [         # asks for existing work rights: a Student or Graduate visa can meet this in the UK
    r"must (already )?have (the |an )?(existing |current |full )?right to work", r"must be (legally )?authori[sz]ed to work",
    r"right to work in the uk (is )?(required|essential)", r"(proof of|evidence of) (your )?right to work",
]
FUNDING_STRONG = [
    r"fully[- ]funded", r"\bstipend\b", r"tuition (fee )?waiver", r"(tuition )?fees? (are |will be )?(covered|paid|waived)",
    r"marie (sk[lł]odowska-)?curie", r"\bmsca\b", r"salary scale", r"(gross )?(monthly )?salary of", r"employment contract",
    r"\bsalaried\b", r"tax[- ]free", r"[£€$]\s?\d{1,3}(,\d{3})+\s*(per (annum|year|month)|a year|a month|p\.?a\.?)",
    # Nordic and Dutch doctoral posts are jobs: the advert describes the employment and the pay scale
    r"employment as (a )?(doctoral|phd) (student|candidate)", r"(doctoral|phd) (student|candidate)s? (are|is) employed", r"fixed[- ]term (employment|position) of (four|4)",
    r"salary (is |will be )?(set|placed|determined|according to)", r"placed on the salary (scale|ladder)", r"monthly salary", r"(doctoral|phd) salary scale",
    r"research fellow(ship)? \(stipendiat\)|\bstipendiat\b", r"(TV-L|TVöD) E ?13",
]
FUNDING_WEAK = [
    r"\bfunded\b", r"studentship", r"scholarship", r"\bbursary\b", r"\bfellowship\b", r"\bukri\b", r"\besrc\b", r"\bepsrc\b",
    r"\bahrc\b", r"\bbbsrc\b", r"\bnerc\b", r"\bmrc\b", r"\bdfg\b", r"\berc\b", r"\bnwo\b", r"doctoral (training|landscape)",
    r"\bdtp\b", r"\bcdt\b",
]
FUNDING_NEG = [
    r"self[- ]funded", r"\bno funding\b(?! (?:to (?:support|cover)|for) (?:immigration|visa|relocation|travel) costs)", r"\bunfunded\b", r"funding is not available", r"applicants must (secure|provide) (their own )?funding",
    r"(uk|home)(/eu)? (students|applicants|nationals|candidates) only", r"home fee (status )?(students|applicants)? ?only",
    r"only (open|available) to (uk|home)", r"eligible for home fees? only",
]

FELLOW_PAID = [
    r"fully[- ]funded", r"\bfunded (fellowship|programme|program|position|placement|opportunity|residency)", r"\bstipends?\b",
    r"\bsalar(y|ied|ies)\b", r"\bhonorari(um|a)\b", r"\bbursar(y|ies)\b", r"living allowance", r"\bpaid (fellowship|position|placement|role|programme|program|residency)",
    r"(travel|accommodation|tuition|housing|flights?)[a-z ,]{0,40}(costs |expenses |fees )?(are |is |will be )?(covered|paid for|provided|reimbursed|included)",
    r"all expenses", r"cover(s|ed)? (all |the )?(costs|travel|accommodation|tuition|expenses)",
    r"(fellows|participants|recipients|successful applicants) (will )?receive (a |an )?(monthly |annual |one-off )?(stipend|grant|salary|award|allowance|honorarium|payment)",
    r"grants? of (up to )?[£€$]", r"\bcompensat(ed|ion)\b",
]
FELLOW_NEG = [
    r"\bunpaid\b", r"\bno (stipend|salary|compensation|honorarium|funding)\b", r"(is|are) not (paid|funded)", r"self[- ]funded",
    r"volunteer (role|position|basis)", r"(only|exclusively) (open|available) to (us|u\.s\.|american|uk|british|eu) (citizens|nationals|residents)",
    r"\b(us|u\.s\.|american) citizens (only|or (lawful )?permanent residents)", r"must be (a )?(us|u\.s\.) (citizen|national|resident)s?",
]
FUNDERS = re.compile(r"(?i:funded|supported|sponsored|made possible|financed|backed) by (the )?[A-Z]|"
                     r"\b(Knight Foundation|Google News Initiative|Open Society|Ford Foundation|Gates Foundation|MacArthur|Luminate|Omidyar|"
                     r"Mozilla Foundation|Wellcome|Leverhulme|British Academy|UKRI|ESRC|AHRC|Rockefeller|Carnegie|Fulbright|Chevening|"
                     r"Commonwealth Scholarship|DAAD|Erasmus|European Commission|Horizon Europe|Marie Sk)")
# languages a role may require; profile.json lists the ones the user speaks
LANGS = ["French", "German", "Dutch", "Spanish", "Italian", "Portuguese", "Russian", "Ukrainian", "Polish", "Turkish", "Arabic", "Persian",
         "Farsi", "Pashto", "Dari", "Urdu", "Hindi", "Bengali", "Bangla", "Tamil", "Telugu", "Marathi", "Gujarati", "Punjabi", "Nepali",
         "Sinhala", "Burmese", "Thai", "Vietnamese", "Indonesian", "Malay", "Korean", "Japanese", "Mandarin", "Cantonese", "Chinese",
         "Hausa", "Swahili", "Somali", "Amharic", "Tigrinya", "Oromo", "Afaan Oromoo", "Igbo", "Yoruba", "Pidgin", "Kyrgyz", "Uzbek", "Azeri",
         "Serbian", "Kinyarwanda", "Hebrew", "Greek", "Swedish", "Danish", "Norwegian", "Finnish", "Czech", "Hungarian", "Romanian", "Welsh"]
_L = "|".join(sorted(LANGS, key=len, reverse=True))
LANG_TITLE_RX = re.compile(rf"\b({_L})\b", re.I)
LANG_TITLE_CTX = re.compile(r"\bBBC\b|\bservice\b|language|speak|translat|interpret|\bdars\b|\bdesk\b|bilingual|\bnative\b", re.I)
LANG_REQ_RX = re.compile(rf"(fluen(t|cy)|native|proficien(t|cy)|business[- ]level|excellent|strong|good|written and (spoken|oral)|spoken and written|"
                         rf"command of|ability to (speak|write|read))\s+(\w+\s+){{0,3}}?(in |of )?(?P<l1>{_L})\b|"
                         rf"\b(?P<l2>{_L})\b[^.;]{{0,30}}\b(essential|required|mandatory|is a must)|\b(?P<l3>{_L})[- ](speaking|speaker)s?\b", re.I)
SOFT_LANG = re.compile(r"desirable|advantage|a plus|nice to have|preferred|bonus|beneficial|welcome", re.I)
# course sellers posting 'trainee' adverts that are really paid training
SPAM_RX = re.compile(r"no experience (needed|required)\W{0,3}\(ref|course fees?|pay for (the|your) (course|training)|"
                     r"(award[- ]winning|international|global|virtual) internship program(me)?s?|internships? abroad|"
                     r"(program(me)?|placement|participation) fees?|apply to our .{0,40}internship program|"
                     r"(funded|free) training (and|then) (a )?guaranteed|guaranteed (job|interview)|career (change|switch) programme|"
                     r"training provider|kick-?start your (new )?career in (it|data|tech|digital)|"
                     r"(complete|study) (our|an online) (course|qualification) (and|then)|(our|we) (partner|work) with (hundreds of )?employers to place", re.I)
STOP = {"en": {"the", "and", "of", "to", "in", "for", "with", "you", "our", "we", "will", "is", "are", "on", "as", "your", "this"},
        "fr": {"le", "la", "les", "des", "et", "pour", "avec", "vous", "nous", "une", "est", "dans", "sur", "du", "au", "vos"},
        "de": {"der", "die", "das", "und", "für", "mit", "sie", "wir", "ist", "ein", "eine", "im", "zu", "von", "auf", "bei"},
        "nl": {"het", "een", "en", "van", "voor", "met", "je", "wij", "jij", "ons", "zijn", "op", "bij", "naar", "ook", "jouw"},
        "sv": {"och", "att", "som", "är", "vi", "du", "på", "av", "ett", "till", "om", "inom", "vid", "har", "kommer", "ska", "eller", "dig", "oss", "vår"},
        "no": {"og", "å", "som", "er", "vi", "du", "på", "av", "et", "til", "om", "innen", "ved", "har", "skal", "eller", "ein", "eit", "ikkje", "deg", "oss", "vår"},
        "da": {"og", "at", "som", "er", "vi", "du", "på", "af", "et", "til", "om", "inden", "ved", "har", "skal", "eller", "ikke", "dig", "os", "vores"},
        "fi": {"ja", "on", "tai", "sekä", "että", "kanssa", "tehtävä", "tehtävään", "hakemus", "yliopisto", "olet", "meillä", "voit", "joka",
               "jotka", "myös", "sinun", "ovat", "tutkimus", "työ"}}
OTHER_LANGS = ("fr", "de", "nl", "sv", "no", "da", "fi")


HOURS_RX = re.compile(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*(?:(?:-|–|—|to)\s*(\d{1,2}(?:\.\d{1,2})?)\s*)?(?:working )?(?:hours|hrs|hr|h)\b\s*(?:(?:per|a|each|every|/)\s*(?:working )?week|p\.?w\.?\b)|"
                      r"\bhours(?: of work)?\s*:?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:per|a|/)\s*week|(?:working|work) week of (\d{1,2}(?:\.\d{1,2})?) hours", re.I)
HOURS_LABEL_RX = re.compile(r"^[ \t]*(?:(?:contracted |working |paid )?weekly hours|hours per week|hours of work|contracted hours|hours)\s*:\s*(\d{1,2}(?:\.\d{1,2})?)"
                            r"(?:\s*(?:[-–—]|to)\s*(\d{1,2}(?:\.\d{1,2})?))?[ \t]*(?:hours|hrs|h)?[ \t]*[.\]]?[ \t]*$", re.I | re.M)
HOURS_MIN_RX = re.compile(r"\b(?:at least|minimum(?: of|:)?)\s*$", re.I)
DAYS_RX = re.compile(r"\b([1-5]|one|two|three|four|five)\s*days?\s*(?:per|a|each|/)\s*week", re.I)
WHERE_RX = re.compile(r"office|on[- ]?site|in[- ]person|hybrid|remote(ly)?|from home|\bwfh\b|home[- ]working|in the studio|commut|travel|campus|attend", re.I)
FT_RX = re.compile(r"\bfull[- ]time\b", re.I)
PT_RX = re.compile(r"\bpart[- ]time\b", re.I)
SCHEDULE_RX = re.compile(r"^Working pattern: (full|part)[- ]time\.?$", re.I | re.M)
FTE_RX = re.compile(r"\bfull[- ]time\b(?=[ -](?:equivalent|salary|rate)|\s+employees?\b)", re.I)
WORDNUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def hours_of(title, text):
    """Weekly hours stated in the advert: {'per_week': float or None, 'full_time': bool, 'part_time': bool, 'phrase': str}."""
    blob = f"{title}\n{text}"
    schedule = SCHEDULE_RX.search(blob)
    out = {"per_week": None, "full_time": bool(FT_RX.search(FTE_RX.sub("", blob))), "part_time": bool(PT_RX.search(blob)), "phrase": ""}
    if schedule:
        out.update(full_time=schedule[1].lower() == "full", part_time=schedule[1].lower() == "part")
    for pattern in (HOURS_RX, HOURS_LABEL_RX):
        for match in pattern.finditer(blob):
            hours = [float(number) for number in match.groups() if number]
            maximum = max(hours)
            if not 1 <= maximum <= 60:
                continue
            if len(hours) == 1 and HOURS_MIN_RX.search(blob[max(0, match.start() - 22):match.start()]):
                out["minimum"] = True
            if maximum > (out["per_week"] or 0):
                out["per_week"], out["phrase"] = maximum, one_phrase(match.group())
    # 'N days a week' counts as working days only when it isn't about where you work ('2 days a week in the office' on a
    # hybrid full-time job), and never on an advert that says full-time without also saying part-time
    if out["per_week"] is None and not (out["full_time"] and not out["part_time"]):
        for d in DAYS_RX.finditer(blob):
            around = blob[max(0, d.start() - 70):d.end() + 60]
            if WHERE_RX.search(around):
                continue
            n = WORDNUM.get(d.group(1).lower()) or int(d.group(1))
            out["per_week"], out["phrase"], out["days"] = n * 7.0, one_phrase(d.group(0)), n
            break
    return out


def one_phrase(s):
    return re.sub(r"\s+", " ", s).strip()[:60]


def advert_language(text):
    """'en', or the code of another language when the opening of the advert is clearly written in it."""
    words = re.findall(r"[a-zà-ÿ]+", (text or "")[:900].lower())
    if len(words) < 25:
        return "en"
    n = {k: sum(1 for w in words if w in v) for k, v in STOP.items()}
    other = max(OTHER_LANGS, key=lambda k: n[k])
    return other if n[other] >= 8 and n[other] > 1.5 * n["en"] else "en"


def languages_required(title, text):
    """Languages the role needs (title of a language service, or 'fluent in X' / 'X essential' in the advert)."""
    out = set()
    if LANG_TITLE_CTX.search(title or ""):
        out |= {m.group(1).title() for m in LANG_TITLE_RX.finditer(title or "")}
    for sent in re.split(r"(?<=[.!?;])\s+|\n+", text or ""):
        if SOFT_LANG.search(sent):
            continue
        for m in LANG_REQ_RX.finditer(sent):
            lang = m.group("l1") or m.group("l2") or m.group("l3") or ""
            if lang:
                out.add(lang.title())
    return sorted(out)


ROLE_RULES = [
    ("Journalism", r"journalis|reporter|editor\b|editors\b|editorial|newsroom|correspondent|producer|presenter|sub-?editor|fact[- ]?check|"
                   r"osint|\bwriter\b|podcast|broadcast|\bnews\b|newsletter|copy ?editor|columnist|anchor|investigat|video journalist|researcher, .*(series|bbc|news)"),
    ("Comms & policy", r"communications?|press officer|media (officer|relations|manager|executive)|\bpr\b|public (affairs|relations)|policy|campaign|"
                       r"advocacy|social media|content (officer|manager|executive|lead)|engagement|parliament|government affairs"),
    ("Data & research", r"\bdata\b|analyst|analytics|insight|research|statistic|visuali[sz]ation|graphics|dashboard|evaluation|osint analyst"),
    ("Academia & PhDs", r"\bph\.?d\b|doctoral|studentship|lecturer|professor|postdoc"),
    ("Tech & AI", r"engineer|developer|software|machine learning|\bml\b|\bai\b|product manag|designer|\bux\b|architect"),
]
ROLE_RX = [(r, re.compile(rx, re.I)) for r, rx in ROLE_RULES]
ROLES = [r for r, _ in ROLE_RULES] + ["Other"]


def role_of(title, category, text=""):
    if category == "phd":
        return "Academia & PhDs"
    for src in (title or "", (text or "")[:400]):
        for r, rx in ROLE_RX:
            if rx.search(src):
                return r
    return "Other"


POS_RX = re.compile("|".join(SPONSOR_POS), re.I)
NEG_RX = re.compile("|".join(SPONSOR_NEG), re.I)
RTW_RX = re.compile("|".join(RIGHT_TO_WORK), re.I)
FELLOW_PAID_RX = re.compile("|".join(FELLOW_PAID), re.I)
FELLOW_NEG_RX = re.compile("|".join(FELLOW_NEG), re.I)
FUND_STRONG_RX = re.compile("|".join(FUNDING_STRONG), re.I)
FUND_WEAK_RX = re.compile("|".join(FUNDING_WEAK), re.I)
FUND_NEG_RX = re.compile("|".join(FUNDING_NEG), re.I)

# ---------------------------------------------------------------- categories and fields
INTERN_RX = re.compile(r"\b(intern|interns|internship|internships|placement year|industrial placement|summer (?:analyst|placement|associate|studentship)|placement student|year in industry|"
                       r"work experience|co-?op|apprentice(ship)?|working student|werkstudent)\b", re.I)
INTL_RX = re.compile(r"international (students?|applicants?|candidates?) (are |is )?(welcome|eligible|encouraged|can apply|may apply)|"
                     r"open to (all|international) (students?|applicants?|nationalities)|regardless of nationality|any nationality|"
                     r"(available|open) to (both )?(home|uk) and international|home (and|&) international (students?|applicants?|fees?)|"
                     r"(covers|including|includes) (the )?international (tuition )?fees?|overseas (students?|applicants?) (are )?(welcome|eligible)|"
                     r"(open to|welcomes?|accept(s|ing)?) (applications |applicants |journalists |candidates )?(from )?(all|any) (countries|country|nationalit(y|ies))|"
                     r"(journalists|applicants|candidates|fellows) from (around|across|all over) the world|(applicants|journalists|candidates|applications) (from )?worldwide|"
                     r"(welcome|accept)s? applications? from international (?:applicants?|candidates?|journalists?|students?)|"
                     r"open globally|anywhere in the world|international (journalists|applicants|fellows|candidates) (are )?(welcome|eligible|encouraged)|"
                     r"(help|assist|support) (you )?with (the |your )?visa (application|process)", re.I)
ELIG_RX = re.compile(r"(open to|eligible|eligibility|applicants from|journalists from|citizens of|nationals of|based in)[^.]{0,80}"
                     r"\b(india|indian|south asia|global south|developing (countries|nations)|low[- ] and middle[- ]income|lmics?|commonwealth)", re.I)
POSTDOC_RX = re.compile(r"post[- ]?doctoral|postdoktor|post[- ]?doc\b", re.I)
PHD_RX = re.compile(r"\bph\.?d\b|doctoral|doctorate|studentship|promovend|doktorand|research student|stipendiat|"
                    r"ph\.?d\.?-(stipend|studerende)|v[äa]it[öo]skirjatutkija|tohtorikoulutettava", re.I)
FELLOW_RX = re.compile(r"\bfellow(s|ship|ships)?\b|\bresidenc(y|ies)\b", re.I)
NOT_FELLOW_RX = re.compile(r"\b(research|teaching|clinical|postdoctoral|post-doctoral|senior|honorary|principal|associate|junior research) fellow", re.I)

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


ACADEMIC_JOB_RX = re.compile(r"postdoc|post-doctoral|lecturer|professor|assistant|associate|researcher|engineer|fellow\b|"
                             r"manager|officer|technician|coordinator|director|head of|analyst|scientist", re.I)


STAFF_TITLE_RX = re.compile(r"\b(?:officer|co-?ordinator|manager|administrator|adviser|advisor|director|executive|consultant|specialist)\b", re.I)


def category_of(title, default="job"):
    t = title or ""
    if INTERN_RX.search(t):
        if STAFF_TITLE_RX.search(t) and not re.search(r"\bintern(?:ship)?s?\b", t, re.I):
            return "job"                 # 'Work Experience Officer' runs placements; it isn't one
        return "internship"
    if PHD_RX.search(POSTDOC_RX.sub(" ", t)):    # 'Doctoral Researcher or Postdoctoral Researcher' is still a PhD post
        return "phd"
    if POSTDOC_RX.search(t):                     # 'Postdoctoral' contains 'doctoral' but is a job after the PhD
        return "job"
    if default == "phd" and not ACADEMIC_JOB_RX.search(t):   # PhD sites also list staff jobs
        return "phd"
    if is_fellowship(t) or default == "fellowship":
        return "fellowship"
    return "job"


def is_fellowship(title):
    """Fellowship programmes, not academic posts called 'Research Fellow' or senior think-tank roles."""
    return bool(FELLOW_RX.search(title or "")) and not NOT_FELLOW_RX.search(title or "")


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


VISA_ROUTE = "No sponsorship, but a Student or Graduate visa lets you work in the UK (Student visa: 20 hours a week in term time)"
AMOUNT_RX = re.compile(r"(stipend|salary|grant|honorarium|bursary|allowance|award)[^.]{0,80}[£€$]\s?\d|"
                       r"[£€$]\s?\d[\d,.]*\s?[kK]?[^.]{0,50}(stipend|salary|grant|honorarium|bursary|allowance|per (month|year|annum))", re.I)


def sponsor_read(title, text):
    """Sentences that refuse sponsorship, ask for existing work rights, or offer sponsorship. A sentence that
    refuses ('we cannot offer visa sponsorship') never also counts as an offer."""
    sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", f"{title}\n{text}") if s.strip()]
    hard = [s for s in sents if NEG_RX.search(s)]
    soft = [s for s in sents if RTW_RX.search(s) and not NEG_RX.search(s)]
    pos = [s for s in sents if POS_RX.search(s) and not NEG_RX.search(s)]
    return hard, soft, pos


def clip(sents, limit=2):
    return [s.strip() if len(s.strip()) <= 260 else s.strip()[:257] + "…" for s in sents[:limit]]


GRAD_ROUTE = ("Says it won't sponsor a visa: open to you once you're on the Graduate visa (from September 2027), "
              "which needs no sponsor")
LOCALS_ONLY_RX = re.compile(r"\bnationals? only\b|\bonly (open )?to nationals\b|\bopen to nationals\b|\bnational (officer|consultant|personnel)\b|"
                            r"\bNPSA\b|\bNOA\b|\bNOB\b|\bNOC\b|\btier 1 (&|and) 2\b|\binternal (candidates|applicants) only\b|"
                            r"\b(open|restricted) to internal\b", re.I)


def classify(item, source):
    """Fill category, field, role, badge, signals, clauses, salary. Returns (keep, reason)."""
    title, text = item["title"], item.get("text", "")
    blob = f"{title}\n{text}"
    if LOCALS_ONLY_RX.search(title):          # UN 'national officer' posts, 'Tier 1 & 2' (staff) calls
        return False, "only for nationals of that country or internal staff"
    item["category"] = category_of(title, item.pop("category_hint", None) or source.get("category", "job"))
    item["fellowship"] = item["category"] == "fellowship"
    # the organisation's own name must not decide the field ("Financial Times Data Journalist")
    org = item.get("org") or ""
    title_wo_org = re.sub(re.escape(org), " ", title, flags=re.I) if len(org) > 2 else title
    item["field"] = "Academia & PhDs" if item["category"] == "phd" else field_of(title_wo_org, text, source.get("field"))
    item["role"] = role_of(title_wo_org, item["category"], text)
    if item["category"] == "phd" and not item.get("salary"):
        # A research budget or a tuition figure is not the student's income.
        pay_lines = [line for line in text.splitlines() if re.search(r"\b(?:stipend|salary|maintenance (?:grant|allowance))\b", line, re.I)]
        item["salary"] = salary_of("\n".join(pay_lines))
    else:
        item["salary"] = item.get("salary") or salary_of(text)
    item["langs"] = languages_required(title, text)
    item["advert_lang"] = advert_language(text)
    item["spam"] = bool(SPAM_RX.search(blob))
    item["hours_raw"] = hours_of(title, text)
    signals, clauses = [], []
    cat = item["category"]
    if INTL_RX.search(blob):
        item["intl"] = True
        signals.append("Open to international applicants" if cat != "phd" else "Open to international students")
    if ELIG_RX.search(blob):
        item["intl"] = True
        signals.append("Open to applicants from India or the Global South")

    if cat == "phd":
        neg = FUND_NEG_RX.search(blob)
        if neg and not re.search(r"fully[- ]funded", blob, re.I):
            return False, "self-funded or home students only"
        if neg:   # 'fully funded, UK students only'
            return False, "home students only"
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
    elif cat == "fellowship":
        if FELLOW_NEG_RX.search(blob):
            return False, "unpaid, or only for citizens of another country"
        hard, soft, pos = sponsor_read(title, text)
        if hard or soft:
            if item.get("country") != "GB":
                return False, "advert rules out sponsorship"
            item["visa_route"] = True
            signals.append(VISA_ROUTE)
            clauses = clip(hard or soft)
        elif pos:
            item["intl"] = True
            signals.append("Advert offers visa support")
        # Funding is "confirmed" only when at least two independent checks agree.
        checks = []
        if FELLOW_PAID_RX.search(blob):
            checks.append("Advert says fellows are paid or costs are covered")
            clauses = clauses or sentences_with(text or title, FELLOW_PAID_RX)
        if item.get("salary") or AMOUNT_RX.search(blob):
            checks.append("Stipend or grant amount given")
        if FUNDERS.search(blob):
            checks.append("Funder named")
    else:
        hard, soft, pos = sponsor_read(title, text)
        h = item.get("hours_raw") or {}
        part_time = bool(h.get("part_time")) or (h.get("per_week") is not None and h["per_week"] <= 20)
        uk_route = item.get("country") == "GB" and (cat == "internship" or part_time)   # the Student visa covers these
        contradiction = False
        if hard or (soft and not pos):
            if not uk_route and item.get("country") != "GB":
                item["badge"] = "No sponsorship"
                item["signals"] = ["Advert rules out sponsorship"]
                item["clauses"] = clip(hard or soft)
                return False, "advert rules out sponsorship" if hard else "asks for existing right to work"
            item["visa_route"] = True
            if uk_route:
                signals.append(VISA_ROUTE)
            else:                               # a full-time UK job that won't sponsor: open to you on the Graduate visa
                item["grad_only"] = True
                signals.append(GRAD_ROUTE)
            clauses = clip(hard or soft)
            pos = []
        elif soft and pos:
            contradiction = True
            signals.append("The advert mentions sponsorship but also asks for existing right to work: ask the employer")
            clauses = clip(pos + soft)
        # Sponsorship is "confirmed" only when at least two independent checks agree and nothing contradicts them
        # (pay below the visa threshold is checked in settle()).
        checks = []
        if pos and not contradiction:
            checks.append("Advert states visa sponsorship")
            clauses = clip(pos)
        if not item.get("visa_route"):
            if item.get("on_register"):
                checks.append(item.get("register_label") or "On a government sponsor register")
            if item.get("visa_feed"):
                checks.append("Job board flags the role as visa-sponsored")
            if source.get("sponsor_history"):
                checks.append("Employer has sponsored visas before")
        item["contradiction"] = contradiction
    item["checks"] = checks
    strong = len(checks) >= 2 and not item.get("contradiction")
    item["badge"] = "Verified" if strong else "Likely" if checks else "Check Description"
    signals = checks + signals
    if item.get("remote"):
        signals.append("Remote")
    item["signals"] = signals
    item["clauses"] = clauses
    return True, ""


def enrich(item, text):
    """Re-derive the advert-based fields for a listing carried over from an earlier run (its source wasn't fetched this
    hour), so new rules apply to it too. Sponsorship evidence from the source (register, board flag) is kept."""
    title = item.get("title", "")
    blob = f"{title}\n{text}"
    item["langs"] = languages_required(title, text)
    item["advert_lang"] = advert_language(text)
    item["spam"] = bool(SPAM_RX.search(blob))
    item["hours_raw"] = hours_of(title, text)
    if item.get("category") == "job" and is_fellowship(title):
        probe = dict(item, text=text, category_hint="fellowship")
        keep, _ = classify(probe, {})
        if not keep:
            return False
        for k in ("category", "fellowship", "badge", "checks", "signals", "clauses", "intl", "visa_route"):
            item[k] = probe.get(k)
    org = item.get("org") or ""
    item["role"] = role_of(re.sub(re.escape(org), " ", title, flags=re.I) if len(org) > 2 else title, item.get("category"), text)
    return True


def settle(item):
    """Final check once pay is known: advertised pay below the visa threshold contradicts sponsorship."""
    if item.get("category") in ("job", "internship") and item.get("badge") == "Verified" and (item.get("visa_pay") or {}).get("status") == "below":
        item["badge"] = "Likely"
        item["signals"] = item.get("signals", []) + ["Pay is below the visa threshold, so sponsorship can't be confirmed"]
