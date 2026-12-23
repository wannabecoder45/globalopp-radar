"""Profile topics and advert evidence used by the opportunity filters."""

import re

import classifier


TOPICS = {
    "data-journalism": "Data journalism",
    "osint": "OSINT & investigations",
    "data-analyst": "Data analyst",
    "media-phd": "Media, AI & society PhDs",
    "journalism-funding": "Reporting fellowships & grants",
}

DATA = re.compile(
    r"\b(?:data(?:[- ]driven|[- ]led)?|computational|database|statistical|statistics|computer[- ]assisted) "
    r"(?:journalis[tm]s?|report(?:ers?|ing(?!\s+(?:analyst|manager|lead|officer)))|correspondents?|editors?|news|storytelling|stories|producers?)|"
    r"\b(?<!motion )(?:graphics(?:[/ ]multimedia)?|interactives?(?: graphics)?|data visuali[sz]ation) "
    r"(?:reporters?|journalis[tm]s?|editors?|producers?|developers?|designers?|interns?(?:hips?)?)\b|"
    r"\bvisuals? (?:reporters?|journalis[tm]s?|editors?|producers?|interns?(?:hips?)?)\b|"
    r"\b(?:reporters?|journalists?|editors?|producers?), (?:visuals|graphics)(?: intensive)?\b|"
    r"\b(?:newsroom|news apps?|news applications?|interactive news|editorial tools?) "
    r"(?:developers?|engineers?|development|programmers?|data scientists?|analytics)\b|\bvisual journalism\b|"
    r"\b(?:information|infographics?) designers?\b|\bdata (?:&|and) forensics\b|\bdata (?:desk|unit)\b|"
    r"\bvisual (?:projects?|stories|storytelling|investigations?) (?:editors?|producers?|journalists?|reporters?)\b|"
    r"\beditorial data (?:analysts?|scientists?|journalists?|editors?)\b|"
    r"\bdata scientists?\b.{0,24}\b(?:newsroom|editorial)\b", re.I,
)
OSINT = re.compile(
    r"\b(?:osint|open[- ]source (?:intelligence|investigat\w+|verification|reporting)|"
    r"(?:digital|visual) investigat\w+|digital forensic\w*|information integrity|information operations|election integrity|"
    r"(?:mis|dis)information|foreign information manipulation|coordinated inauthentic behavio[u]r|"
    r"fact[- ]?check\w*|(?:news|editorial|content) verification|BBC Verify|"
    r"algorithmic accountability|AI accountability|algorithm(?:ic)? audits?|AI audits?|"
    r"platform accountability|investigative (?:reporters?|journalists?|reporting)|FOIA (?:reporter|editor|investigat\w+))\b", re.I,
)
ACADEMIC = re.compile(
    r"\b(?:political communication|digital media|digital democracy|digital politics|"
    r"media (?:studies|research|and (?:communication|democracy|politics))|"
    r"communication (?:research|studies)|journalism studies|computational (?:communication|social science)|"
    r"AI (?:and|&) society|AI governance|AI ethics|responsible AI|"
    r"artificial intelligence (?:and|&) society|societal (?:impacts?|effects?) of AI|"
    r"platform governance|news ecosystems?|journalism)\b", re.I,
)
REPORTING_FUND = re.compile(
    r"\b(?:journalis[tm]s?|(?:investigative|cross[- ]border|public[- ]interest|original|"
    r"data[- ]driven) reporting|newsrooms?|investigative projects|media accountability|"
    r"reporting grants?)\b", re.I,
)
REPORTING_ROLE = re.compile(
    r"\b(?:reporter|journalis[tm]|editor|writer|correspondent|newsroom|news intern|news producer|"
    r"media fellow|investigative producer|graphics|visuals)\b", re.I,
)
INVESTIGATION_ROLE = re.compile(
    r"\b(?:research\w*|investigat\w+|analyst|reporter|journalis[tm]|editor|producer|"
    r"fellowship|officer|specialist|lead|project manager|interns?(?:hips?)?)\b", re.I,
)
DUTY = re.compile(
    r"\b(?:you will|you'll|your (?:role|duties|responsibilities)|the ideal candidate|this (?:role|position))\b|"
    r"^(?:[•*–-]\s*)?(?:[\w -]{2,50}:\s*)?(?:conduct|carry out|lead|perform|publish|build|produce|report|"
    r"research|investigate|analyse|analyze|oversee|gather|verify|develop|use|apply|write|design)\b", re.I,
)
DATA_DUTY = re.compile(
    r"\b(?:data visuali[sz]ation|data analysis|analy[sz](?:e|ing) (?:[\w-]+ ){0,4}(?:data|datasets)|"
    r"statistical analysis|news graphics|interactives|public records and data|data[- ]led stories|"
    r"arguments based on data and research)\b", re.I,
)
INVESTIGATION_TITLE = re.compile(
    r"\b(?:integrity investigator|investigative researcher|threat intelligence analyst|(?<!business )intelligence analyst|"
    r"due diligence (?:analyst|researcher|investigator)|investigations? (?:analyst|researcher)|digital investigator|"
    r"open[- ]source investigator|intelligence researcher|geopolitical analyst|political risk analyst)\b", re.I)
# In a reporter's duties, "fact-checking" usually means checking their own copy ("rigorous fact-checking to ensure accuracy"),
# which nearly every newsroom asks for. Only fact-checking aimed at other people's claims or material counts as verification work.
ROUTINE_FACT_CHECK = re.compile(
    r"\bfact[- ]?check\w*(?![^.;]{0,60}\b(?:claims?|viral|online|social media|(?:mis|dis)information|rumou?rs?|images?|videos?|"
    r"footage|statements?|politicians?|hoax\w*)\b)", re.I)
# Data analyst roles: the analyst jobs that use the same skills as data journalism (not finance, credit or sales analysts).
DATA_ANALYST = re.compile(
    r"\b(?:(?:data|insights?|business intelligence|BI|analytics|reporting|statistical|audience|digital|research data|"
    r"performance|people data|product data)\s+analysts?|analysts?,? (?:data|insights?|analytics)|"
    r"(?:data|analytics|data science) (?:intern(?:ship)?s?|graduates?|apprentice(?:ship)?s?|placements?)|"
    r"data visuali[sz]ation (?:analyst|officer|specialist))\b", re.I)
PR_ROLE = re.compile(
    r"\b(?:public relations|press officer|marketing|seo|communications officer|"
    r"brand strategist|social media manager|media relations|corporate communications)\b", re.I,
)
PR_DESK = re.compile(r"\b(?:our|the) (?:PR (?:&|and) Comms|corporate communications|marketing|public relations) team\b", re.I)
OPTIONAL = re.compile(r"\b(?:desirable|nice to have|preferred|a plus|not required)\b", re.I)
DOCTORAL = re.compile(r"\b(?:ph\.?d|dphil|doctoral|studentship|doktorand|stipendiat)\b", re.I)
FUNDING_CALL = re.compile(r"\b(?:fellowships?|grants?|studentships?|visiting researcher)\b", re.I)

# An advert can refer to a visa requirement, an eligibility assessment, or an actual offer.
VISA = (
    r"(?:visa sponsorship|employment sponsorship|immigration sponsorship|sponsorship|"
    r"(?:work permit|work visa|immigration) sponsorship|"
    r"(?:skilled worker|H[- ]?1B|O[- ]?1|J[- ]?1|blue card|kennismigrant) (?:visa|sponsorship)|"
    r"certificates? of sponsorship|work visas?)"
)
OFFER = re.compile(
    rf"\b(?:{VISA}\s*(?:for (?:[\w-]+ ){{0,5}}?(?:role|positions?|candidates?|applicants?)\s*)?"
    rf"(?:(?:is|are|will be|can be)\s+)?(?:available|provided|offered|included)\b|"
    rf"{VISA}\s*:\s*(?:yes|available|offered|provided)\b|"
    rf"(?:(?:this|the) (?:job|role|vacancy|position|post)|we|the (?:employer|university|company))\s+"
    rf"(?:do |can |will )?(?:offer|provide|arrange|support)s? (?:[\w-]+ ){{0,5}}?{VISA}\b|"
    rf"(?:we|the (?:employer|company|university))\s+(?:do |can |will )?sponsors? "
    rf"(?:[\w-]+ ){{0,6}}?(?:visas?|work permits?|H[- ]?1B|O[- ]?1|J[- ]?1)\b|"
    rf"(?:(?:we|the employer)\s+)?(?:are |is )?(?:happy|able|willing) to "
    rf"(?:sponsor (?:[\w-]+ ){{0,5}}?visas?|provide (?:[\w-]+ ){{0,4}}?{VISA})\b|"
    rf"this (?:job|role|vacancy|post|position) (?:can|will) be sponsored\b)", re.I,
)
REFUSAL = re.compile(
    rf"\b(?:does not qualify|doesn't qualify|not eligible|ineligible) for (?:[\w-]+ ){{0,6}}?{VISA}\b|"
    rf"\b(?:no|without) (?:any )?(?:visa |immigration |employment |work permit )?sponsorship\b|"
    rf"\b{VISA} (?:is |will be )?(?:unavailable|not (?:available|provided|offered|possible))\b|"
    rf"\b(?:can't|cannot|won't|won’t|do not|does not|will not|unable to) "
    rf"(?:[\w-]+ ){{0,5}}?(?:{VISA}|sponsor (?:[\w-]+ ){{0,4}}?visas?)\b", re.I,
)
UNCERTAIN = re.compile(
    r"\b(?:may|might|could|case[- ]by[- ]case|subject to approval|where possible|"
    r"eligible to apply|eligible for|assess eligibility|likely|possibly|not guaranteed|considered)\b", re.I,
)
RIGHTS_REQUIRED = re.compile(
    r"\b(?:must (?:already )?(?:hold|have)|requires?) (?:an? |the )?(?:full |existing |unrestricted |current )"
    r"(?:right to work|work authori[sz]ation|work permit)\b", re.I,
)
FREELANCE_TITLE = re.compile(r"\b(?:freelance|(?:independent )?contractor|self[- ]employed)\b", re.I)
FREELANCE = re.compile(
    r"\b(?:independent contractor agreement|on a self[- ]employed basis|freelance (?:position|role|contract)|"
    r"this (?:is|will be) (?:an? )?(?:independent contractor|freelance)\b)\b", re.I,
)
UNPAID = re.compile(r"\b(?:unpaid (?:role|position|traineeship|internship|placement)|(?:internship|placement|position|role) (?:is |will be )?unpaid|(?:pay|salary|remuneration):\s*unpaid|volunteer(?:ing)? (?:role|position|basis)|expenses[- ](?:only|paid))\b", re.I)


def sentences(text):
    return [line.strip() for line in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z0-9])", text or "") if line.strip()]


def relevant_title(title):
    return bool((DATA.search(title) or OSINT.search(title) or DOCTORAL.search(title) or FUNDING_CALL.search(title)
                 or REPORTING_ROLE.search(title) or INVESTIGATION_TITLE.search(title)) and not PR_ROLE.search(title))


def topics(item, text):
    title = item.get("title") or ""
    category = item.get("category") or item.get("category_hint") or ""
    subject = f"{title}\n{text[:2100]}"
    tags = []
    if category == "phd":
        if any(pattern.search(subject) for pattern in (ACADEMIC, DATA, OSINT)):
            tags.append("media-phd")
    if category == "fellowship" or item.get("fellowship"):
        if any(pattern.search(subject) for pattern in (REPORTING_FUND, DATA, OSINT, ACADEMIC)):
            tags.append("journalism-funding")
    is_programme = category in {"phd", "fellowship"}
    # a PR or comms desk is not a newsroom, unless the title itself is a data journalism one (a data journalist in a
    # research company's comms team still does data journalism)
    if not is_programme and (PR_ROLE.search(title) or (PR_DESK.search(text[:800]) and not DATA.search(title))):
        return tags
    duties = "\n".join(part for part in sentences(text[:7200]) if DUTY.search(part) and not OPTIONAL.search(part))
    if DATA.search(title) or (REPORTING_ROLE.search(title) and (DATA.search(duties) or DATA_DUTY.search(duties))):
        tags.append("data-journalism")
    osint_duties = ROUTINE_FACT_CHECK.sub(" ", duties)
    if OSINT.search(title) or INVESTIGATION_TITLE.search(title) or (INVESTIGATION_ROLE.search(title) and OSINT.search(osint_duties)):
        tags.append("osint")
    if DATA_ANALYST.search(title):
        tags.append("data-analyst")
    return tags


def evidence_quote(parts, patterns, exclude=None):
    for line in parts:
        if exclude and exclude.search(line):
            continue
        for pattern in patterns:
            match = pattern.search(line)
            if not match:
                continue
            start = max(0, match.start() - 65)
            end = min(len(line), max(match.end() + 100, start + 180))
            quote = re.sub(r"\s+", " ", line[start:end]).strip()
            return ("…" if start else "") + quote + ("…" if end < len(line) else "")
    return ""


def sponsorship(text):
    parts = sentences(text)
    refusal = evidence_quote(parts, (REFUSAL, classifier.NEG_RX))
    if refusal:
        return {"status": "unavailable", "quote": refusal}
    offer = evidence_quote(parts, (OFFER,), exclude=UNCERTAIN)
    rights = evidence_quote(parts, (RIGHTS_REQUIRED, classifier.RTW_RX))
    if offer:
        return {"status": "offered" if not rights else "conflicting", "quote": rights or offer}
    if rights:
        return {"status": "existing-rights", "quote": rights}
    mentions = evidence_quote(parts, (classifier.POS_RX,))
    if mentions:
        return {"status": "mentioned", "quote": mentions}
    return {"status": "unstated", "quote": ""}


# A shortcut is narrower than the underlying category. In particular, being a
# graduate requirement, or being on a salaried-country board, is insufficient.
SUMMER = re.compile(r"\bsummer\b.{0,42}\b(?:intern(?:ship)?s?|placement|analyst|programme|associate)\b|"
                    r"\b(?:intern(?:ship)?s?|placement)\b.{0,42}\bsummer\b|\b(?:starting|start date)\s*:\s*summer\b", re.I)
GRADUATE = re.compile(r"\b(?:graduates?|new grad|grad scheme|grad programme|graduate[- ]trainee)\b", re.I)
GRAD_FIELD = re.compile(r"\b(?:journalis\w*|report(?:ing|er)|news\w*|editorial|media|communications?|markets|"
                        r"intelligence|investigations?|data|analyst|analytics|insights?|research|policy|digital|"
                        r"economics?|information|politics|financial|trainee programme)\b", re.I)
GRAD_EXCLUDE = re.compile(r"\b(?:post[- ]?graduate|under[- ]?graduate|graduate research assistant|graduate teaching|"
                          r"graduate (?:recruitment|recruiter)|recruitment consultant|management trainee|financial planner|"
                          r"graduate (?:sales|engineer)|sales|software engineer|machine learning engineer)\b", re.I)
TWO_ONE = re.compile(r"\b(?:2\s*:\s*1|2\.1(?=\s+(?:degree|or above|or higher|and above))|upper second[- ]class)\b", re.I)
PENULTIMATE = re.compile(r"\b(?:penultimate[- ]year|return(?:ing)? to (?:university|your studies|full[- ]time education)|"
                         r"(?:current|enrolled) undergraduate students? only)\b", re.I)
FUNDING = re.compile(r"\b(?:fully[- ]funded|funded (?:ph\.?d|doctoral|studentship)|stipend|salaried|monthly salary|"
                     r"salary scale|salary of|salary (?:is|will be)|maintenance (?:grant|allowance)|"
                     r"employment as (?:a )?(?:doctoral|phd) (?:student|candidate)|(?:TV-L|TVöD) E ?13)\b", re.I)
NO_STIPEND = re.compile(r"\b(?:no (?:maintenance |living )?stipend|without (?:a )?stipend|fees[- ]only|"
                        r"(?:stipend|salary) (?:is )?not (?:included|provided|available|offered))\b", re.I)


def application_signals(item, text):
    title, category = item.get("title", ""), item.get("category")
    item["pathway"], item["application_checks"] = "", []
    notes = item["application_checks"]
    if category == "phd":
        blob = title + "\n" + text
        if FUNDING.search(blob) and not (classifier.FUND_NEG_RX.search(blob) or NO_STIPEND.search(blob)):
            item["pathway"] = "funded"
            notes.append("Check international tuition cover, stipend and any earlier departmental deadline.")
        return
    if category not in {"job", "internship"} or item.get("student_work_restriction"):
        return
    if category == "internship" and (re.search(r"\bsummer\b", title, re.I) or SUMMER.search(text[:3000])):
        item["pathway"] = "summer"
    if (category == "job" and GRADUATE.search(title) and GRAD_FIELD.search(title) and not GRAD_EXCLUDE.search(title)):
        item["pathway"] = "graduate"
    if category == "internship" or item["pathway"]:
        if category == "internship" and not item.get("salary") and not re.search(r"\b(?:paid|living wage|hourly rate|stipend)\b", text, re.I):
            notes.append("Pay is unclear. Confirm it with the employer before applying.")
        if TWO_ONE.search(text):
            notes.append("2:1 mentioned. Check whether a master's or equivalent qualifies.")
        if PENULTIMATE.search(text):
            notes.append("Check the requirement to return to study after the placement.")
        if item.get("remote") and not item.get("country"):
            notes.append("Confirm UK-based remote work with the employer.")
        if item["pathway"] == "summer" and not item.get("student_hours_stated"):
            notes.append("Confirm weekly hours and your course dates before committing to summer work.")
        if item["pathway"] == "graduate":
            notes.append("Check the start date against your course end and the employer’s work authorisation terms.")


def annotate(item, text):
    item["topics"] = topics(item, text)
    item["targeted_lead"] = False
    if item.get("category") in {"job", "internship"} and not item.get("fellowship"):
        item["sponsorship"] = sponsorship(text)
        hours = item.get("hours_raw") or {}
        title = item.get("title") or ""
        restriction = ""
        if FREELANCE_TITLE.search(title) or FREELANCE.search(text):
            restriction = "Freelance or self-employed work"
        elif re.search(r"\bunpaid\b", title, re.I) or UNPAID.search(f"{title}\n{text}") or (item.get("salary") or "").strip().lower() == "unpaid":
            restriction = "Unpaid or expenses only"
        item["student_work_restriction"] = restriction
        item["student_hours_stated"] = bool(
            item.get("country") == "GB" and hours.get("per_week") is not None and hours["per_week"] <= 20
            and not hours.get("days") and not hours.get("full_time") and not hours.get("minimum") and not restriction
        )
    application_signals(item, text)


def keep_as_targeted_lead(item, why):
    """Retain topical adverts in the broad feed when the profile only lacks reach or title evidence."""
    if not item.get("topics") or item.get("category") not in {"job", "internship"}:
        return False
    if why in {"job title doesn't match your profile", "weak match for your profile"}:
        return True
    return (why.startswith(("abroad, and nothing says", "US job:"))
            and item.get("region") in {"EU", "UK", "US"}
            and item.get("sponsorship", {}).get("status") not in {"unavailable", "existing-rights", "conflicting"})


def bump_score(item):
    if not item.get("topics"):
        return
    offer = (item.get("sponsorship") or {}).get("status") == "offered"
    fit = item.get("fit") or 0
    item["fit"] = min(100, round(fit + (8 + 6 * offer) * (1 if fit <= 60 else (100 - fit) / 40)))      # never piles up at 100
    item["fit_terms"] = list(dict.fromkeys([TOPICS[tag] for tag in item["topics"]] + (item.get("fit_terms") or [])))[:8]


def reach_unverified(why):
    return why.startswith(("abroad, and nothing says", "US job:"))
