"""Personal career gate: relevance and actual eligibility are separate from sponsorship evidence."""
import datetime as dt
import re

VERSION = "personal-v5"
COURSE_END = dt.date(2027, 9, 30)  # conservative planning boundary; confirm official completion
PRIORITY = re.compile(r"\b(reuters|bloomberg|financial times|bbc|cnn|warner bros|guardian|economist|bellingcat|dow jones|associated press|politico|icij|occrp|semafor|axios|financial news|channel 4|sky news|thomson reuters)\b", re.I)
ROLE = re.compile(r"\b(journalis\w*|reporter|correspondent|newsroom|news desk|news editor|newsletter editor|markets editor|business editor|editorial|digital (?:news|video|content) producer|news producer|video journalist|data visuali[sz]ation|graphics (?:editor|journalist|reporter|producer)|fact[- ]check\w*|osint|open[- ]source investigat\w*|investigative (?:reporter|researcher|journalist)|news (?:intern|trainee|programming|production)|(?:research|policy|data|economic|intelligence|media|audience|financial) analyst|research assistant|research associate|policy researcher|media researcher|trainee researcher|research (?:intern|trainee|officer|coordinator)|policy (?:intern|trainee|officer|assistant)|media and digital officer|communications (?:officer|assistant|intern|trainee)|(?:ai|technology|tech|digital|platform) policy|news engineering)\b", re.I)
EDITOR = re.compile(r"\b(journalis\w*|reporter|correspondent|newsroom|news desk|news editor|newsletter editor|markets editor|editorial|news producer|graphics editor|fact[- ]check\w*|osint|open[- ]source investigat\w*)\b", re.I)
TOPIC = re.compile(r"\b(computational journalism|data journalism|journalis\w*|news media|news consumption|newsrooms?|political communication|digital media|media and democracy|media studies|media governance|misinformation|disinformation|fact[- ]check\w*|platform (?:accountability|governance|transparency|regulation)|algorithmic (?:accountability|transparency|governance|auditing)|ai (?:transparency|accountability|governance|policy|regulation|ethics)|artificial intelligence (?:governance|policy|transparency|accountability)|digital democracy|computational social science|information integrity|online harms|digital public sphere|consumer ai|data visuali[sz]ation)\b", re.I)
ADJACENT = re.compile(r"\b(media|news|public policy|financial markets|economics|economic research|international trade|taxation|elections|public sector|democracy|open data|investigat\w*|data visuali[sz]ation|regulatory policy|digital governance|political science|consumer protection|social science)\b", re.I)
BLOCK_ROLE = re.compile(r"\b(compliance|aml|kyc|fraud|sanctions|anti[- ]money laundering|quantitative (?:researcher|trader|analyst)|quant|trader|trading|actuar\w*|sales|account executive|business development|recruiter|customer success|software engineer|machine learning engineer|devops|security engineer|data engineer|data scientist|research scientist|clinical|nurse|nursing|pharma\w*|biotech|warehouse|driver|technician|postdoc\w*|post[- ]doctoral|professor|lecturer|chief|vice president|director|head of|senior staff|principal engineer|legal counsel|legal editor)\b", re.I)
BLOCK_PHD = re.compile(r"\b(chemistry|catalyst|hydrogen storage|battery|protein|genom\w*|clinical|neuro\w*|biomedical|quantum|robotics|computer vision|drug discovery|hydrolog\w*|agricultur\w*|forestry|material science|mechanical engineering|civil engineering|electrical engineering|wet lab)\b", re.I)
NEG_SP = re.compile(r"\b(?:no (?:visa |work permit )?sponsorship|(?:cannot|can not|can't|unable to|not able to|will not|won't|do not|don't|does not|doesn't) (?:offer |provide |support )?(?:visa |immigration )?sponsor\w*|(?:visa )?sponsorship (?:is )?not (?:available|offered|provided|possible)|not eligible for (?:visa )?sponsorship|without (?:the need for )?(?:(?:current or future|future|visa|employment) )*sponsorship)\b", re.I)
UNRESTRICTED = re.compile(r"\b(?:unrestricted (?:right to work|work authori[sz]ation|work rights)|(?:right|eligible|authori[sz]ed) to work[^.\n]{0,65}without restriction|(?:citizenship|security clearance) (?:is )?required|must be (?:a |an )?(?:us|u\.s\.|uk|british|eu) citizen|(?:three|3) years[^.\n]{0,50}(?:residen|lived in (?:the )?uk)|(?:must|only)[^.\n]{0,40}(?:currently be an undergraduate|undergraduate students only)|(?:must|only)[^.\n]{0,35}(?:currently enrolled in a phd|phd students only)|must (?:have|hold) a (?:phd|doctorate))\b", re.I)
SP_YES = re.compile(r"\b(?:(?:visa|work permit|immigration|skilled worker|h-?1b) sponsorship (?:is )?(?:available|offered|provided)|(?:this|the) (?:role|job|position) (?:is eligible for|offers|includes) (?:skilled worker |visa |work permit )?sponsorship|(?:we|employer) (?:offer|provide) (?:skilled worker |visa |work permit )sponsorship|(?:we|the company|employer) (?:can|will|are able to|offer|provide) (?:offer |provide )?(?:visa |immigration |work permit )sponsorship|(?:we|the company) sponsor (?:work |employment |skilled worker )?visas|(?:will|can) sponsor (?:a |your |the )?(?:work |employment |skilled worker )?visa|certificate of sponsorship (?:will|can) be (?:issued|provided)|sponsorship (?:is )?available for (?:this|the) (?:role|position))", re.I)
SP_MAY = re.compile(r"\b(?:visa sponsorship|skilled worker|h-?1b|work permit|immigration support|relocation assistance|blue card|recognised sponsor)\b", re.I)
NO_FUND = re.compile(r"\b(?:self[- ]funded|unfunded|no funding|funding is not available|(?:home|uk)(?: fee status)? (?:students|applicants|candidates|fees) only|only (?:open|available|eligible) to (?:home|uk) (?:students|applicants|nationals)|(?:international|overseas)[^.\n]{0,80}(?:pay the difference|fee difference|fund the difference|cover the difference|additional tuition fees)|(?:home|uk) (?:tuition )?fees only)\b", re.I)
FULL_FUND = re.compile(r"\b(?:fully[- ]funded|full funding|full scholarship)\b", re.I)
STIPEND = re.compile(r"\b(?:stipend|maintenance allowance|living allowance|living costs|doctoral salary)\b", re.I)
INT_FEES = re.compile(r"\b(?:full (?:international|overseas) (?:tuition )?fees|(?:international|overseas) (?:tuition )?fees (?:are |will be )?(?:fully )?(?:covered|paid|waived)|(?:covers?|covering|pays?|waives?) (?:the )?(?:full )?(?:international|overseas) (?:tuition )?fees|(?:full )?tuition fees (?:for|at) (?:international|overseas) (?:students|rates))\b", re.I)
SALARIED = re.compile(r"\b(?:employment contract|salaried doctoral|salaried phd|doctoral employee|salary scale|gross monthly salary|salary of|collective labour agreement|monthly gross salary|paid doctoral position)\b", re.I)
FUND_HINT = re.compile(r"\b(?:funded|studentship|scholarship|stipend|ukri|esrc|ahrc|msca|marie sk[łl]odowska|dfg|nwo|salary scale|employment contract|fellowship)\b", re.I)
PHD = re.compile(r"\b(?:ph\.?d\.?|doctoral|doctorate|studentship|promovend\w*|doktorand\w*)\b", re.I)
HOURS = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*(?:(?:[-–—]|to)\s*(\d{1,2}(?:\.\d+)?)\s*)?(?:hours?|hrs?|h)\s*(?:per\s*week|a\s*week|weekly|/\s*(?:week|wk)|pw\b|p/w\b)", re.I)
FULL_TIME = re.compile(r"\bfull[- ]?time\b|\bfull time\b|\b1\.0\s*fte\b", re.I)
PART_TIME = re.compile(r"\bpart[- ]?time\b|\bpart time\b|\bjob[- ]share\b", re.I)
SELF = re.compile(r"\b(?:self[- ]employed|independent contractor|on a freelance basis|freelance contract|contract for services)\b", re.I)
DATES = re.compile(r"\b(?:(?:start(?:ing| date)?|commenc(?:e|ement|ing)|intake|begin(?:ning|s)?|from|starts|entry)\s*[:–-]?\s*(?:(?:on|in|around|the) )?(?:(\d{1,2})\s+)?(january|february|march|april|may|june|july|august|september|october|november|december)\s+(20\d{2})|(?:(january|february|march|april|may|june|july|august|september|october|november|december)\s+(20\d{2})\s+(?:start|intake|entry)))", re.I)
MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}


def candidate_title(title, org=""):
    return bool(title and (ROLE.search(title) or PHD.search(title) or (PRIORITY.search(org) and re.search(r"\b(editor|producer|intern|internship|fellowship|trainee|graduate)\b", title, re.I))) and not BLOCK_ROLE.search(title))


def start_date(item, text):
    raw = item.get("start_date")
    if raw:
        try:
            return dt.date.fromisoformat(str(raw)[:10])
        except ValueError:
            pass
    m = DATES.search(text)
    if m:
        day, month, year = m.group(1), m.group(2) or m.group(4), m.group(3) or m.group(5)
        try:
            return dt.date(int(year), MONTHS[month.lower()], int(day or 1))
        except ValueError:
            pass
    return None


def evidence(text, rx):
    m = rx.search(text)
    if not m:
        return ""
    return re.sub(r"\s+", " ", text[max(0, m.start()-45):m.end()+65]).strip()[:220]


def assess(item, now=None):
    """Return (keep, reason), mutating evidence fields. Unknowns never become eligible."""
    today = now or dt.date.today()
    title = item.get("title") or ""
    desc = item.get("text") or item.get("summary") or ""
    kind = str(item.get("job_types") or "").replace("FullTime", "Full-time").replace("PartTime", "Part-time")
    text = title + "\n" + desc + "\n" + kind
    cc, cat, org = item.get("country") or "", item.get("category") or "job", item.get("org") or ""
    priority = bool(PRIORITY.search(org))
    phd = cat == "phd" and bool(PHD.search(title)) and not BLOCK_ROLE.search(title)
    fellow = bool(item.get("fellowship"))
    if cat == "phd" and not phd:
        return False, "not a doctoral vacancy"
    if (not phd and UNRESTRICTED.search(text)) or (cat == "internship" and PHD.search(title)):
        return False, "work rights, residence or qualification barrier"
    if item.get("deadline") and item["deadline"][:10] < today.isoformat():
        return False, "deadline passed"
    if phd:
        if BLOCK_PHD.search(title) or not (TOPIC.search(title) or (TOPIC.search(desc) and (ADJACENT.search(title) or re.search(r"\b(?:social science|communication|politic|governance|digital|media|democracy)\w*\b", title, re.I)))):
            return False, "doctoral topic outside research profile"
        if NO_FUND.search(text):
            return False, "self-funded, home-only or fee gap"
        if not (FUND_HINT.search(text) or FULL_FUND.search(text) or SALARIED.search(text)):
            return False, "no funding evidence"
        funding = bool((cc == "GB" and INT_FEES.search(text) and STIPEND.search(text)) or (cc and cc != "GB" and SALARIED.search(text)) or (cc and cc != "GB" and FULL_FUND.search(text) and STIPEND.search(text) and re.search(r"\btuition (?:fees|waiver)\b", text, re.I)))
        start = start_date(item, text)
        if start and start <= COURSE_END:
            return False, "doctoral start before MSc completion"
        if not start and re.search(r"\b(?:immediate start|start immediately|as soon as possible)\b", text, re.I):
            return False, "doctoral start before MSc completion"
        admissions = re.search(r"\b(?:first[- ]class|2:1|upper second)[^.\n]{0,40}(?:undergraduate|bachelor|honours|honors)\b", text, re.I)
        ready = bool(funding and start and not admissions)
        label = "Funded doctoral position" if funding else "Funding / overseas fees to verify"
        why = ("Funding stated; confirm admission and immigration requirements." if funding else "Funding mentioned, but full international fee coverage or salaried status is not established.")
        if not start: why += " Confirm a start after September 2027."
        if admissions: why += " Confirm whether a relevant Masters can satisfy entry requirements."
        matches = TOPIC.findall(text)
        fit = min(98, 78 + (10 if TOPIC.search(title) else 0) + (5 if cc in {"GB","NL","DE","BE"} else 0))
        item.update(target_status="ready" if ready else "review", target_label=label, target_reason=why,
                    badge="Verified" if funding else "Check Description", signals=[label], clauses=[s for s in (evidence(text, INT_FEES), evidence(text, STIPEND), evidence(text, SALARIED), evidence(text, FULL_FUND)) if s],
                    sponsorship_status="Not assessed", funding_status="Confirmed" if funding else "Unclear", fit=fit, fit_terms=list(dict.fromkeys(matches))[:6], start_date=start.isoformat() if start else None, priority=80 if ready else 30, work_hours=None)
        return True, ""
    if BLOCK_ROLE.search(title) or re.search(r"\bfreelance\b", title, re.I) or SELF.search(desc):
        return False, "role outside profile or self-employment"
    editorial = bool(EDITOR.search(title) or (priority and re.search(r"\b(editor|producer)\b", title, re.I)))
    if not (ROLE.search(title) or editorial or (priority and cat == "internship" and re.search(r"\b(?:news|media|journalism|editorial|digital video|business programming|graphics|data|content|reporting)\b", title, re.I)) or (fellow and TOPIC.search(title))):
        return False, "title outside career profile"
    if not editorial and not (priority or ADJACENT.search(title) or TOPIC.search(title) or ADJACENT.search(desc) or TOPIC.search(desc)):
        return False, "generic analyst or communications role without domain alignment"
    if re.search(r"\b(?:native|fluent|fluency in|professional proficiency in|c1|c2)[^.\n]{0,35}\b(?:german|dutch|french|danish|swedish|norwegian|finnish|spanish|mandarin|japanese|korean|arabic)\b", desc, re.I):
        return False, "mandatory language not in profile"
    start = start_date(item, text)
    hours = []
    for m in HOURS.finditer(text):
        before = re.split(r"[.!?;\n]", text[max(0, m.start()-120):m.start()])[-1]
        if re.search(r"\b(?:student visa|visa (?:limit|allows|restriction)|permitted to work|legal limit|at least|minimum (?:of|availability)|no fewer than)\b", before, re.I):
            continue
        hours.append(float(m.group(2) or m.group(1)))
    max_hours = max(hours) if hours else None
    neg = bool(NEG_SP.search(text))
    positive = bool(SP_YES.search(desc)) and bool(re.search(r"\b(?:visa|immigration|work permit|skilled worker|h-?1b|certificate of sponsorship)\b", desc, re.I)) and not neg
    feed_evidence = item.get("visa_feed") is True and not neg
    licensed = bool(item.get("on_register")) and not neg
    sponsorship = "No" if neg else "Confirmed" if positive else "Employer marked" if feed_evidence else "Licensed employer" if licensed else "Unclear"
    future = bool(start and start > COURSE_END)
    uk = cc == "GB"
    full = bool(FULL_TIME.search(title + "\n" + kind)) or bool(FULL_TIME.search(desc) and not PART_TIME.search(desc) and max_hours is None)
    # Current Student permission and future career relevance are separate.
    incompatible = not future and (not uk or full or (max_hours is not None and max_hours > 20))
    sponsor_lead = cat == "job" and sponsorship in ("Confirmed", "Employer marked", "Licensed employer")
    if incompatible and not sponsor_lead:
        if max_hours is not None and max_hours > 20 and not future:
            return False, "hours exceed 20 before course completion"
        if not future and full:
            return False, "full-time before or without confirmed post-course start"
        return False, "overseas work before confirmed post-course start"
    if not uk and not sponsor_lead and not (cat == "internship" and future and positive):
        return False, "overseas role lacks sponsorship evidence"
    if incompatible and sponsor_lead:
        status, label = "career", "Career lead • not eligible now"
        why = "Current hours or location are incompatible with the MSc schedule/work permission. Use this as a future employer lead; the present vacancy may close before graduation."
    elif future and uk:
        status, label = "review", "Post-MSc start • work permission pending"
        why = "Start is after September 2027. Graduate or other work permission must be secured; not yet granted."
        if neg: why += " Employer does not sponsor; check future work-rights requirements."
    elif uk and max_hours is not None and max_hours <= 20:
        status, label = "ready", f"UK • up to {max_hours:g} h/week"
        why = "Advertised weekly hours fit the 20-hour cap, subject to total hours across jobs and employer checks. Sponsorship is not required for permitted Student work."
        item["visa_pay"] = {"status": "n/a", "label": "", "rule": ""}
    elif uk:
        status, label = "review", "UK • hours to confirm"
        why = "Relevant role, but weekly hours are not confirmed. Ask whether the employer can offer a contract capped at 20 hours/week before applying."
        item["visa_pay"] = {"status": "n/a", "label": "", "rule": ""}
    else:
        status, label = "review", "Post-MSc • sponsorship stated"
        why = "Start is after the course. Confirm role-level sponsorship, visa route, salary and eligibility."
    if sponsor_lead and status != "ready" and (item.get("visa_pay") or {}).get("status") == "below":
        status, label = "career", "Career lead • pay barrier"
        why += " Advertised pay is below the tracked visa threshold; do not treat as an eligible sponsored role."
    fit = min(99, 74 + (12 if editorial else 0) + (8 if priority else 0) + (5 if cat == "internship" else 0) + (3 if TOPIC.search(text) else 0))
    terms = [m.group(0) for m in (ROLE.search(title), TOPIC.search(text), ADJACENT.search(text)) if m]
    item.update(target_status=status, target_label=label, target_reason=why, sponsorship_status=sponsorship, funding_status="Not applicable",
                badge="Verified" if positive else "Likely" if (feed_evidence or licensed) else "Check Description", signals=["Advert explicitly offers sponsorship" if positive else "Advert rules out sponsorship" if neg else "Employer marked sponsorship in job feed; verify advert" if feed_evidence else "Employer is licensed; sponsorship for this role is not confirmed" if licensed else "No explicit sponsorship offer verified"],
                clauses=[s for s in (evidence(text, SP_YES if positive else NEG_SP if neg else SP_MAY), evidence(text, HOURS), evidence(text, DATES)) if s],
                fit=fit, fit_terms=list(dict.fromkeys(terms))[:6], start_date=start.isoformat() if start else None, work_hours=max_hours,
                priority=(100 if status == "ready" and cat == "internship" and priority else 90 if status == "ready" and cat == "internship" else 70 if status == "ready" else 50 if priority and cat == "internship" else 15 if status == "career" and positive else 10 if status == "career" else 20))
    return True, ""
