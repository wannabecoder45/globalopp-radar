"""The radar's publication rules. Source metadata supplies context, never eligibility."""

import hashlib
import re
import unicodedata
from datetime import date

import geo


DATA_JOURNALISM = "Data Journalism"
OSINT = "OSINT"
PHD = "Funded PhD"
FELLOWSHIP = "Fellowship & Grant"
SPONSORED = "Explicitly Sponsored"
FUNDED = "Fully Funded"
INTERNATIONAL = "International Eligible"


def rx(pattern):
    return re.compile(pattern, re.I)


DOCTORAL = rx(
    r"\b(?:ph\.?d\.?|dphil|doctoral|doctorate|doktorand|doktorgrad|promovendus|promotionsstelle|"
    r"stipendiat|väitöskirjatutkija|tohtorikoulutettava|ph.d.-stipendiat|studentship)\b"
)
FORMER_PHD = rx(r"\b(?:post[- ]?doc(?:toral)?|post[- ]doctoral|phd (?:required|preferred|graduate))\b")
FELLOW = rx(r"\b(?:fellowships?|reporting grants?|journalism grants?|"
            r"cross[- ]border grants?|investigative grants?|project grants?|grants? for journalists|"
            r"visiting (?:researcher|scholar|journalist|fellow)s?)\b")
ROLE = rx(r"\b(?:reporters?|journalists?|editors?|correspondents?|writers?|producers?|developers?|"
          r"engineers?|designers?|traineeships?|apprentices?(?:hip)?|interns?(?:hips?)?|"
          r"investigators?|research(?:ers?| (?:assistants?|associates?|fellows?|officers?))|analysts?|"
          r"specialists?|advisers?|advisors?|auditors?|officers?|consultants?|leads?|managers?|"
          r"fact[- ]checkers?|heads?|directors?|verifiers?)\b")
NEWS = rx(r"\b(?:report(?:ers?|ing)|journalis[mt]s?|newsroom|news gathering|editorial|news graphics|"
          r"visual investigations?|interactive news|news (?:intern|producer)|correspondents?|"
          r"public[- ]interest (?:reporting|investigations?))\b")
NEWS_TITLE = rx(r"\b(?:journalis[tm]s?|reporters?|correspondents?|news(?:room)?|editorial|(?:graphics|visuals|data) editors?)\b")
GRANT_TITLE = rx(r"\b(?:grants?|funding (?:opportunity|call))\b")
PROGRAMME_TITLE = rx(r"\b(?:webinars?|trainings?|workshops?|conferences?|courses?|awards? ceremon(?:y|ies)|"
                     r"application (?:guide|tips)|call for papers|meet the|announc(?:es|ed|ing) the winners)\b")
IRRELEVANT_ROLE = rx(
    r"\b(?:public relations|PR (?:manager|officer|intern|director|specialist|executive|assistant|"
    r"consultant|coordinator|lead|and|&)|marketing|SEO|search engine optimi[sz]ation|"
    r"social[- ]media (?:manager|management|officer|executive|intern|coordinator|specialist|producer|"
    r"strategist|editor|lead)|press officer|media relations|corporate communications|"
    r"communications (?:officer|manager|assistant|coordinator|executive)|advertising|"
    r"fundraising|grant(?:s)? (?:writer|officer|manager|administrator)|"
    r"volunteer(?:ing|s)?|unpaid)\b"
)
IRRELEVANT_DUTIES = rx(
    r"\b(?:this (?:is (?:an? )?|role is (?:an? )?)|we are (?:hiring|recruiting) (?:an? )?)"
    r"(?:unpaid|volunteer|marketing|public relations|seo|social media manager)\b"
)
WORK_RESTRICTION = rx(
    r"\b(?:no (?:employment[- ]based |work |immigration |visa |work[- ]permit )?sponsor(?:ship|ing)|"
    r"(?:we |the employer )?(?:can ?not|will not|won't|don't|do not|unable to|not able to|"
    r"does not|doesn't) (?:currently |offer |provide |support |consider )*(?:sponsor(?:ship|ing)?|"
    r"support (?:a |work |employment )?visa)|"
    r"(?:visa|immigration|work(?:ing)? permit|skilled worker) (?:[\w-]+ ){0,3}sponsor(?:ship|ing) "
    r"(?:is |will |are )?(?:currently )?(?:not (?:be )?available|not (?:be )?offered|not (?:be )?provided|"
    r"not supported|unavailable|excluded)|"
    r"not (?:currently )?(?:able|eligible) (?:to sponsor|for (?:visa |work permit )?sponsorship)|"
    r"(?:right to work|work authori[sz]ation|eligible to work|authori[sz]ed to work)"
    r"[^.!?\n]{0,85}\bwithout (?:requiring |the need for |any |visa |employer |employment )*sponsorship|"
    r"(?:sponsor(?:ship|ing)|(?:a |work )?visa) (?:will not|cannot|won't) be (?:provided|offered|supported)|"
    r"(?:work|employment) authori[sz]ation (?:is )?required (?:now and )?(?:without|independent of) sponsorship|"
    r"(?:must (?:already )?have|must hold|requires?) (?:an? )?(?:existing |valid |unrestricted |full )"
    r"(?:legal )?(?:right to work|work authori[sz]ation)|"
    r"(?:must not|do not|should not|cannot) (?:now or in the future )?(?:require|need|seek) "
    r"(?:employment[- ]based |visa |work )?sponsorship|"
    r"sponsorship (?:is|will be) (?:unavailable|not (?:be )?(?:available|offered|provided)))\b"
)
NATIONALITY_RESTRICTION = rx(
    r"\b(?:only (?:open |available |eligible )?to|(?:applicants|candidates|you) must be|"
    r"only|limited to|restricted to|requires?)\s+(?:an? |the )?"
    r"(?:[\w. -]{1,45} )?(?:citizens?(?:hip)?|nationals?|permanent residents?)\b"
    r"|\b(?:U\.?\s*S\.?|United States|American|U\.?K\.?|British|E\.?U\.?|European Union|"
    r"EU/EEA|UK/EU|UK and EU|home|domestic) (?:citizens?|nationals?|students?|applicants?|applicants "
    r"with permanent residence)\s+(?:only\b|or (?:lawful )?permanent residents\b)"
    r"|\b(?:citizens?(?:hip)?|nationality) (?:is )?required\b"
)
UNPAID = rx(
    r"\b(?:unpaid(?!\s+(?:leave|breaks?|time off|care|carers?|internships? (?:in |are not )))|"
    r"volunteer(?:s|ing)? (?:roles?|positions?|placements?|basis|opportunit(?:y|ies))|"
    r"(?:no|without) (?:a |any )?(?:stipend|compensation|salary|funding)|"
    r"(?:is|are) not (?:paid|funded)|"
    r"(?:applicants|candidates) must (?:secure|provide) (?:their own|external) funding|"
    r"(?:tuition|fee) (?:difference|shortfall) (?:must be|is) (?:covered|paid) by (?:the )?(?:student|applicant))\b"
)
CLOSED = rx(
    r"\b(?:(?:applications?|recruitment|the call|the application window) "
    r"(?:(?:are|is|has|have) )?(?:now |currently )?(?:closed|not (?:yet )?open)(?! on\b| by\b)|"
    r"no longer (?:accepting applications|open for applications|available for applications)|"
    r"this (?:job|vacancy|position|opportunity|posting) (?:has expired|is closed|is no longer (?:available|accepting applications))|"
    r"(?:applications?|the application (?:window|period)) (?:will |are due to )?(?:re)?open(?:s)?\s+(?:on|in)\b|"
    r"not currently accepting applications)\b"
)
VISA_TERM = (
    r"(?:visa sponsorship|sponsorship (?:for (?:a |the )?)?(?:work visas?|visas?|employment|"
    r"skilled worker|job candidates)|(?:skilled worker|employment[- ]based|work visa|immigration) sponsorship|"
    r"(?:certificate|certificates) of sponsorship|(?:H[- ]?1B|O[- ]?1|J[- ]?1)(?: visa| sponsorship)?|"
    r"(?:EU )?Blue Card|highly skilled migrant(?: visa| permit)?|knowledge migrant(?: visa| permit)?|"
    r"work(?:ing)? (?:visa|permit)(?: sponsorship| support)?)"
)
VISA = rx(
    rf"\b(?:{VISA_TERM} (?:is |are |will be )?(?:(?:available|offered|provided)\b|supported\b)|"
    rf"{VISA_TERM}\s*:\s*(?:yes|available|provided|offered)\b|"
    rf"(?:we|the (?:employer|university|organisation|organization|company|programme|program)|"
    rf"this (?:role|position|post|job|vacancy)) (?:can |will )?(?:offer|offers|provide|provides|"
    rf"support|supports|arrange|arranges) (?:[\w-]+ ){{0,4}}?{VISA_TERM}\b|"
    rf"(?:visa|work permit|skilled worker|H[- ]?1B|O[- ]?1|J[- ]?1|Blue Card) (?:support|sponsorship) "
    rf"(?:for (?:[\w-]+ ){{0,5}})?(?:is )?(?:included|available|provided)|"
    rf"(?:we|the (?:company|university|employer)) (?:can |will )?sponsors? "
    rf"(?:[\w-]+ ){{0,5}}?(?:visas?|work permits?|H[- ]?1B|O[- ]?1|J[- ]?1|skilled worker|blue card)\b|"
    rf"(?:eligible for|qualifies for) (?:skilled worker visa |work visa |employment )?sponsorship\b|"
    rf"(?:will be|are) sponsored for (?:an? )?(?:work visa|H[- ]?1B|O[- ]?1|J[- ]?1|skilled worker visa)\b)"
    rf"(?!\s+(?:elsewhere|by another employer|at your own expense))"
)
INTL = rx(
    r"\b(?:international (?:and (?:domestic|home) )?(?:students?|applicants?|candidates?|journalists?|"
    r"researchers?|fellows?|applications?) (?:are |will be |can )?(?:welcome[ds]?|eligible|encouraged|"
    r"considered|apply)|(?:open|available|welcome[ds]?|encourage[sd]?|accept(?:ing|s)?) "
    r"(?:applications? )?(?:to |from |for )?(?:[\w-]+ and )?international "
    r"(?:students?|applicants?|candidates?|journalists?|researchers?|applicants|applic[a-z]+)|"
    r"(?:open|available|applications? accepted) to (?:all|any) (?:nationalities|citizenships|countries)|"
    r"regardless of (?:[\w-]+ or )?(?:citizenship|nationality|country of origin)|"
    r"(?:open to |welcome from |accepts? |seeking )?(?:journalists?|applicants?|candidates?|"
    r"researchers?|newsrooms?|media organi[sz]ations?) (?:based )?(?:from|in) "
    r"(?:any country|all countries|anywhere in the world|around the world|across the world|"
    r"across the globe|worldwide|all over the world)|"
    r"(?:journalists?|applicants?|newsrooms?) (?:in the (?:united states|U\.?S\.?) and abroad|"
    r"working (?:anywhere in the world|worldwide)|from the (?:united states|U\.?S\.?) and other countries)|"
    r"(?:open to|we welcome|accept(?:ing|s)? applications from) (?:eligible )?"
    r"(?:all |both )?(?:domestic and international|UK and international|US and international|"
    r"international and domestic) (?:students?|applicants?|candidates?|researchers?|journalists?)|"
    r"international applications? (?:are )?accept(?:ed|able)|"
    r"open to:\s*(?:UK and |home and )?international (?:students?|applicants?|candidates?)|"
    r"(?:journalists?|candidates?|newsrooms?|applicants?) (?:are )?eligible worldwide|"
    r"(?:journalists?|news outlets?|newsrooms?|applicants?).{0,95}\b(?:from|based in|resid(?:ing|e) in) "
    r"(?:at least )?(?:two|more than one|multiple|different) (?:different )?countries.{0,75}"
    r"\b(?:eligible|apply|applications?)|"
    r"applicants must be (?:legally )?(?:residing|based) in (?:at least )?two different countries|"
    r"open (?:to (?:[\w-]+ ){0,5}|for applications )?(?:worldwide|globally|internationally))\b"
)
FULL = rx(r"\b(?:fully[- ]funded|full[- ]funding (?:is |will be )?(?:provided|includes|covers))\b")
STIPEND = rx(r"\b(?:stipends?|living allowance|maintenance grant|maintenance allowance|"
             r"salary scale|monthly salary|annual salary|tax[- ]free bursary)\b")
TUITION = rx(
    r"\b(?:full (?:waiver of |coverage of )?(?:[\w-]+ )?(?:tuition |university )?fees|"
    r"full (?:international )?tuition|(?:international |overseas )?(?:tuition )?fees (?:are |will be )?"
    r"(?:covered in full|fully (?:covered|paid|waived)|waived)|"
    r"(?:covers?|waives?|pays?) (?:the |all |full )?(?:international |overseas )?tuition(?: fees)?|"
    r"(?:international |overseas )?tuition (?:fees )?(?:waiver|remission)|"
    r"tuition and (?:a )?(?:[\w-]+ )?(?:stipend|living allowance))\b"
)
INTL_FULL = rx(
    r"\b(?:fully[- ]funded (?:[\w-]+ ){0,6}(?:for|open to|available to) international "
    r"(?:students?|candidates?|applicants?)|"
    r"international (?:tuition |student |PhD )?fees (?:are |will be )?(?:fully )?(?:covered|paid|waived)|"
    r"(?:international|overseas) (?:tuition |student )?fee(?:s| difference| differential) "
    r"(?:is |are |will be )?(?:fully )?(?:covered|paid|waived)|"
    r"(?:covers?|includes?|pays?|waives?) (?:the |all |full )?(?:international|overseas) (?:tuition )?fees|"
    r"fully[- ]funded (?:international|UK and international) (?:doctoral |PhD )?(?:studentships?|scholarships?)|"
    r"international students (?:will |are )?not (?:be )?charged the (?:tuition |fee )?(?:difference|shortfall)|"
    r"(?:university|we) (?:will )?(?:cover|waive|pay) (?:the )?(?:tuition |fee )?"
    r"(?:difference|shortfall) (?:in |for )?(?:international|overseas)\b)"
)
HOME_FEES = rx(r"\b(?:home[- ](?:rate|fee)|home (?:tuition )?fees?|(?:UK|domestic) tuition rate)\b")
SALARIED = rx(
    r"\b(?:salaried (?:[\w-]+ ){0,3}(?:position|posts?|appointment|phd|doctorate|employment)|"
    r"(?:(?:gross|monthly|annual|starting|minimum|competitive) )?salary (?:of|between|from|"
    r"scale|range|is|will|according to|[€$£\d])|monthly salary|annual salary|"
    r"(?:TV[- ]L|TVöD)\s*(?:E\s*)?13|Entgeltgruppe\s*(?:E\s*)?13|"
    r"(?:doctoral (?:student|candidate) |phd (?:student|candidate) )?salary (?:ladder|agreement)|"
    r"(?:monthly|gross) (?:pay|remuneration)|salary in accordance with|"
    r"(?:lön|månadslön|loon|brutoloon|bruto maandsalaris|salaris|lønn|løn|palkka)\b.{0,80}"
    r"(?:\d{3,}|lönestege|lönevillkor|kollektivavtal|lønnstrinn|\bkr\b|€|euro|anställning))"
)
EMPLOYED = rx(
    r"\b(?:employment (?:contract|as (?:a )?(?:doctoral|phd))|fixed[- ]term (?:employment|contract|"
    r"position)|(?:doctoral|phd) (?:students?|candidates?|researchers?) (?:are|is|will be) employed|"
    r"(?:contract|employment|appointment|position) (?:of|for) (?:up to )?(?:[2-9]|two|three|four|five) "
    r"years?|full[- ]time employment|(?:salaried|paid) (?:doctoral|phd)|"
    r"anställning|anställningsform|arbeidsavtale|dienstverband|työsuhde|"
    r"be employed|employee benefits|university employees)\b"
)
PAID_FELLOWSHIP = rx(
    r"\b(?:paid (?:fellowship|research appointment|visiting position)|fully[- ]funded|"
    r"(?:fellows?|recipients?|participants?|successful applicants?|selected journalists?) "
    r"(?:will |can )?(?:receive|are paid|are awarded|are provided with|are offered) (?:an? |up to |"
    r"between |[\w-]+ )*(?:stipend|salary|honorari(?:um|a)|living allowance|grants?|"
    r"[€$£]\s*\d)|(?:stipend|grant|award|salary|honorarium|fellowship|funding) (?:of|up to|"
    r"is|valued at|between|amount|ranges from|provides|offers|worth)?\s*(?:(?:USD|EUR|GBP|US)\s*)?"
    r"(?:[€$£]\s*\d|\d[\d., ]+\s*(?:USD|EUR|GBP|euros?))|"
    r"(?:provides?|offers?|includes?) (?:[\w-]+ ){0,4}(?:stipend|living allowance|honorarium)|"
    r"(?:total |available )?grant budget (?:is|of|for) (?:up to )?[€$£]\s*\d|"
    r"supports? costs related to journalistic research|"
    r"(?:reporting|project|production|editorial) (?:costs|expenses) (?:are |will be )?(?:funded|covered|"
    r"reimbursed)|grant funding (?:to cover|for)|cover(?:s|ing) (?:[\w-]+ ){0,3}"
    r"(?:reporting|project|editorial|production) (?:costs|expenses)|"
    r"average (?:size|amount) of (?:[\w-]+ ){0,6}grants? (?:is |are )?[€$£]\s*\d|"
    r"grants? (?:will |can )?(?:cover|fund|support) (?:[\w-]+ ){0,5}"
    r"(?:reporting|investigations?|journalis[mt]|projects?))\b"
)

# Each label is exported as a matched keyword. Exact phrases can match across common spelling variants.
DATA_TOPICS = {
    "data journalism": rx(r"\b(?:computational|data(?:[- ]driven)?|data[- ]led|statistical|database|computer[- ]assisted|"
                          r"data[- ]investigative|investigative data) (?:news(?:room)?|report(?:ers?|ing)|"
                          r"journalis[mt]s?|stories|storytelling|correspondents?|editors?)\b"),
    "newsroom development": rx(r"\b(?:newsroom|news applications?|interactive news|editorial tools?) "
                              r"(?:developers?|engineer(?:ing|s)?|programmers?|tooling|development|software)\b|"
                              r"\b(?:build|develop|maintain)(?:ing)? (?:[\w-]+ ){0,3}(?:tools|software) "
                              r"for (?:the )?newsroom\b"),
    "visual journalism": rx(r"\b(?:graphics|visuals?|multimedia graphics|interactive graphics|interactive visuals?|"
                            r"visual (?:investigations?|storytelling)|data visuali[sz]ation) "
                            r"(?:journalis[mt]s?|reporters?|interns?|editors?|producers?|developers?|designers?)\b|"
                            r"\bvisual journalism\b"),
}
OSINT_TOPICS = {
    "open-source investigations": rx(r"\b(?:OSINT|open[- ]source (?:intelligence|investigat\w+|reporting|verification))\b"),
    "digital investigations": rx(r"\b(?:digital (?:investigat\w+|forensic\w*)|visual investigations?|forensic "
                                r"(?:journalism|investigations?|research)|geolocation (?:and|of) (?:verification|videos?|images?))\b"),
    "information integrity": rx(r"\b(?:disinformation|misinformation|information integrity|information manipulation|"
                                 r"foreign information manipulation|coordinated inauthentic behavio[u]r)\b"),
    "algorithmic accountability": rx(r"\b(?:algorithmic accountability|algorithm(?:ic)? audits?|algorithmic "
                                     r"(?:governance|harms?|transparency)|platform accountability|AI accountability|"
                                     r"AI (?:audits?|auditing|auditors?|governance)|audit(?:ing|s)? (?:of )?(?:AI|algorithms))\b"),
    "verification": rx(r"\b(?:fact[- ]check(?:ing|ers?)|(?:news|editorial|digital|content) verification|"
                        r"(?:verif(?:y|ying|ication of)) (?:user[- ]generated|open[- ]source|images|videos|footage))\b"),
}
ACADEMIC_TOPICS = {
    **DATA_TOPICS, **OSINT_TOPICS,
    "political communication": rx(r"\b(?:political communication|digital democracy|platform governance|"
                                   r"media and (?:politics|democracy)|digital politics|digital public sphere)\b"),
    "digital media": rx(r"\b(?:digital media|digital journalism|digital communication|media and communication|"
                         r"media studies|computational communication|journalism studies|"
                         r"computational (?:social science|media studies)|"
                         r"(?:news|media) (?:ecosystems?|research|studies|audiences))\b"),
    "AI and society": rx(r"\b(?:AI (?:and|&|in) society|AI (?:ethics|policy|and the public interest)|"
                         r"artificial intelligence (?:and|&|in) society|societal (?:impacts?|effects?) of "
                         r"(?:AI|artificial intelligence)|AI[- ]mediated (?:media|communication)|"
                         r"responsible AI (?:governance|in society))\b"),
    "data science for journalism": rx(r"\b(?:data science (?:for|in) (?:news(?:rooms?)?|journalism)|"
                                      r"(?:data science|machine learning|natural language processing) (?:for|in) "
                                      r"(?:journalism|newsrooms?|media research)|automated journalism)\b"),
}
FELLOWSHIP_TOPICS = {
    **ACADEMIC_TOPICS,
    "investigative journalism": rx(r"\b(?:investigative (?:journalis[mt]s?|reporting|reporters?|"
                                     r"projects?)|in[- ]depth (?:journalism|reporting)|"
                                     r"journalistic investigations?)\b"),
    "cross-border reporting": rx(r"\b(?:cross[- ]border (?:investigat\w+|report(?:ing|ers?)|journalis[mt]s?|grants?)|"
                                  r"(?:collaborative|transnational) investigative (?:journalism|reporting))\b"),
    "reporting grant": rx(r"\b(?:reporting grants?|journalism grants?|grants? for journalists)\b"),
}
DATA_METHODS = rx(r"\b(?:data analysis|analy[sz](?:e|ing) data(?:sets)?|data visuali[sz]ation|"
                  r"data[- ]driven (?:methods|investigations?|stories)|statistics|datasets?|"
                  r"interactives|data graphics|statistical analysis)\b")
DUTY = rx(r"\b(?:you(?: will|'ll)|the (?:role|researcher|project|successful candidate) will|"
          r"responsible for|responsibilities include|research (?:will|focus(?:es)? on)|"
          r"(?:conduct|investigate|report|cover|build|lead|produce|create|examine|study|"
          r"explore|develop|research|verify|analyse|analyze)\b)")
TOPIC_CONTEXT = rx(r"\b(?:project|thesis|dissertation|research (?:topic|question|project|focus)|"
                   r"doctoral (?:project|research)|seeks? (?:proposals|applications)|"
                   r"will (?:study|analyse|analyze|focus|investigate|examine|explore)|"
                   r"field(?:s)? of|research on|support(?:s|ing) (?:independent |collaborative )?)\b")
CONTEXT_ONLY = rx(r"\b(?:nice to have|preferred|is a plus|desirable|welcome projects in all fields|"
                   r"equal opportunity employer|ideal but not required|we are an equal opportunity|"
                   r"including but not limited to|examples? (?:include|of previous projects)|"
                   r"prior experience in|exposure to|familiarity with|experience in one of|"
                   r"formerly|past fellows|previous rounds)\b")
GLOBAL = rx(r"\b(?:global(?:ly)?|international|worldwide|anywhere|remote)\b")
EUROPE = rx(r"\b(?:Europe|European Union|EU|EEA|EMEA|Nordics|Scandinavia)\b")
REMOTE_RESTRICTION = rx(r"\b(?:only (?:open to |for |to )?(?:residents|applicants|candidates) (?:of|in|based in)|"
                        r"(?:candidates?|applicants?|you) (?:must|need to) (?:be )?(?:live|reside|located|based) in)\b")


def clean(value):
    return unicodedata.normalize("NFKC", value or "").translate(str.maketrans("’‘–—‑−", "''----"))


def clauses(text):
    return [part.strip() for part in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z0-9])", text) if part.strip()]


def evidence(pattern, parts):
    """Retain a short quote from the exact advert text used by the rule."""
    for part in parts:
        if hit := pattern.search(part):
            start = max(0, hit.start() - 65)
            stop = min(len(part), max(hit.end() + 90, start + 180))
            return ("…" if start else "") + part[start:stop].strip() + ("…" if stop < len(part) else "")
    return ""


def matches(patterns, text):
    return [label for label, pattern in patterns.items() if pattern.search(text)]


def should_read(title):
    """An intentionally wider discovery gate for sources that require a detail request."""
    title = clean(title)
    if IRRELEVANT_ROLE.search(title) or PROGRAMME_TITLE.search(title):
        return False
    return bool(DOCTORAL.search(title) or FELLOW.search(title) or NEWS.search(title) or NEWS_TITLE.search(title)
                or matches(OSINT_TOPICS, title) or matches(DATA_TOPICS, title)
                or (ROLE.search(title) and rx(r"\b(?:media|data|communications|research|investigat\w+|AI|verification|graphics)\b").search(title)))


def classify_topic(title, parts):
    detail = "\n".join(line for line in parts if not CONTEXT_ONLY.search(line))
    duties = "\n".join(line for line in parts if DUTY.search(line) and not CONTEXT_ONLY.search(line))
    project = "\n".join(line for line in parts if TOPIC_CONTEXT.search(line) and not CONTEXT_ONLY.search(line))

    if DOCTORAL.search(title) and not FORMER_PHD.search(title):
        if rx(r"\b(?:admissions?|programme|program)\b").search(title) and not rx(
                r"\b(?:studentship|scholarship|position|researcher|funded|fellowship)\b").search(title):
            return None
        title_terms = matches(ACADEMIC_TOPICS, title)
        topic_terms = matches(ACADEMIC_TOPICS, project)
        if not (title_terms or topic_terms) and rx(r"\b(?:positions?|researcher|candidate|studentship|doctoral student)\b").search(title):
            topic_terms = matches(ACADEMIC_TOPICS, detail[:1500])
        return (PHD, title_terms, topic_terms) if title_terms or topic_terms else None

    if FELLOW.search(title) or GRANT_TITLE.search(title) and (NEWS.search(title) or NEWS.search(detail[:3500])):
        title_terms = matches(FELLOWSHIP_TOPICS, title)
        topic_terms = matches(FELLOWSHIP_TOPICS, project) or matches(FELLOWSHIP_TOPICS, detail[:2200])
        if title_terms or topic_terms:
            return FELLOWSHIP, title_terms, topic_terms
        return None

    if not ROLE.search(title):
        return None
    title_data = matches(DATA_TOPICS, title)
    title_osint = matches(OSINT_TOPICS, title)
    if title_osint:
        return OSINT, title_osint, matches(OSINT_TOPICS, duties)
    if title_data:
        return DATA_JOURNALISM, title_data, matches(DATA_TOPICS, duties)
    duty_data = matches(DATA_TOPICS, duties)
    if NEWS_TITLE.search(title) and (duty_data or DATA_METHODS.search(duties)):
        return DATA_JOURNALISM, [], duty_data or ["data-led reporting duties"]
    duty_osint = matches(OSINT_TOPICS, duties)
    if duty_osint and rx(r"\b(?:investigat\w+|research\w*|analyst|journalis[mt]|reporter|"
                         r"verification|audit\w*|forensic\w*|trust and safety|editor|intern)\b").search(title):
        return OSINT, [], duty_osint
    return None


def location_of(item, source, text, kind):
    location = clean(item.get("location") or "")
    country, region, remote = geo.parse_location(location, item.get("default_country") or source.get("country", ""))
    if country == "NL":
        return country, "Netherlands", remote
    if region in {"UK", "EU", "US"}:
        return country, region, remote
    if not country and EUROPE.search(location):
        return "", "EU", remote
    if country:
        return country, "", remote
    if GLOBAL.search(location):
        return "", "Global/Remote", remote
    if kind == FELLOWSHIP and not location and INTL.search(text):
        return "", "Global/Remote", False
    return "", "", False


def funding_for(kind, body, parts, country, advertised_salary):
    visa = evidence(VISA, parts)
    international = evidence(INTL, parts)
    if kind not in {PHD, FELLOWSHIP}:
        return (SPONSORED, [visa]) if visa else (None, [])
    if kind == FELLOWSHIP:
        award = evidence(PAID_FELLOWSHIP, parts)
        return (INTERNATIONAL, [award, international or visa]) if award and (international or visa) else (None, [])
    if rx(r"\b(?:self[- ]funded|unfunded|partially funded|not fully funded|funding is not guaranteed)\b").search(body):
        return None, []
    employment, salary = evidence(EMPLOYED, parts), evidence(SALARIED, parts)
    if country in geo.EU_EEA and employment and (salary or advertised_salary):
        return FUNDED, [employment, salary or advertised_salary]
    full, tuition, stipend = (evidence(pattern, parts) for pattern in (FULL, TUITION, STIPEND))
    overseas = evidence(INTL_FULL, parts)
    if overseas and (full or stipend):
        return FUNDED, list(dict.fromkeys(filter(None, [overseas, full or stipend, international])))
    if HOME_FEES.search(body):
        return None, []
    if (international or visa) and ((tuition and stipend) or (country != "GB" and full)):
        return FUNDED, list(dict.fromkeys(filter(None, [full, tuition, stipend, international or visa])))
    return None, []


def qualify(item, source, today, deadline, *, upcoming=False):
    """Return publication fields and supporting claims, or a single rejection reason."""
    title = clean(item["title"])
    text = clean(item.get("text") or "")
    parts = clauses(text)
    if (IRRELEVANT_ROLE.search(title) or IRRELEVANT_DUTIES.search(text)
            or NATIONALITY_RESTRICTION.search(text) or UNPAID.search(text)
            or WORK_RESTRICTION.search(text)):
        return None, "excluded role or eligibility restriction"
    if PROGRAMME_TITLE.search(title) or (not upcoming and CLOSED.search(text)):
        return None, "closed or not an opportunity"
    topic = classify_topic(title, parts)
    if topic is None:
        return None, "outside the four target domains"
    kind, title_terms, other_terms = topic
    country, region, remote = location_of(item, source, text, kind)
    if not region or (remote and not country and REMOTE_RESTRICTION.search(text)):
        return None, "outside target geography or location unverified"
    if deadline and deadline != "Rolling":
        try:
            closing = date.fromisoformat(deadline)
        except ValueError:
            return None, "invalid deadline"
        if closing < today:
            return None, "deadline passed"
    status, quotes = funding_for(kind, text, parts, country, item.get("salary"))
    if not status:
        return None, "sponsorship or international funding unverified"
    keywords = list(dict.fromkeys(title_terms + other_terms))
    score = min(100, 48 + 20 * bool(title_terms) + 5 * len(keywords) + 6 * bool(deadline and deadline != "Rolling")
                + 3 * (region in {"UK", "Netherlands"} or country in {"DE", "DK", "FI", "IS", "NO", "SE", "CH"}))
    return {
        "pillar": kind, "country": country, "region": region, "remote": remote,
        "funding_or_visa": status, "fit": score, "fit_terms": keywords, "clauses": quotes,
    }, ""


def listing_id(url, title, organization):
    return hashlib.sha256((url or f"{title.casefold()}|{organization.casefold()}").encode()).hexdigest()
