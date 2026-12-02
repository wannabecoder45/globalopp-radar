"""Location parsing: free-text job locations -> ISO country code, region, remote flag."""
import re

REGIONS = ["UK", "EU", "US", "Canada", "Asia-Pacific", "Remote", "Other"]

EU_EEA = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT",
          "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "NO", "IS", "LI", "CH"}
APAC = {"AU", "NZ", "SG", "JP", "KR", "CN", "HK", "TW", "IN", "ID", "MY", "PH", "TH", "VN", "BD", "LK", "PK", "NP", "MM", "KH", "LA",
        "MN", "BN", "FJ", "PG", "MV", "BT", "TL", "MO"}
# every ISO 3166-1 alpha-2 code, so a trailing ", NG" or ", LV" is read as a country
ISO2 = set("""AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG
CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP
GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS
LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH
PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM
TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW""".split())

COUNTRIES = {
    "united kingdom": "GB", "uk": "GB", "u.k.": "GB", "great britain": "GB", "england": "GB", "scotland": "GB",
    "wales": "GB", "northern ireland": "GB", "britain": "GB", "gb": "GB",
    "united states": "US", "usa": "US", "u.s.": "US", "us": "US", "united states of america": "US", "america": "US",
    "canada": "CA", "ireland": "IE", "republic of ireland": "IE", "netherlands": "NL", "the netherlands": "NL",
    "holland": "NL", "germany": "DE", "deutschland": "DE", "france": "FR", "spain": "ES", "portugal": "PT",
    "italy": "IT", "belgium": "BE", "luxembourg": "LU", "switzerland": "CH", "austria": "AT", "denmark": "DK",
    "sweden": "SE", "norway": "NO", "finland": "FI", "iceland": "IS", "poland": "PL", "czechia": "CZ",
    "czech republic": "CZ", "estonia": "EE", "latvia": "LV", "lithuania": "LT", "greece": "GR", "hungary": "HU",
    "romania": "RO", "bulgaria": "BG", "croatia": "HR", "slovenia": "SI", "slovakia": "SK", "cyprus": "CY",
    "malta": "MT", "australia": "AU", "new zealand": "NZ", "singapore": "SG", "japan": "JP", "south korea": "KR",
    "korea": "KR", "china": "CN", "hong kong": "HK", "taiwan": "TW", "india": "IN", "indonesia": "ID",
    "malaysia": "MY", "philippines": "PH", "thailand": "TH", "vietnam": "VN", "bangladesh": "BD", "sri lanka": "LK",
    "pakistan": "PK", "israel": "IL", "united arab emirates": "AE", "uae": "AE", "saudi arabia": "SA", "qatar": "QA",
    "brazil": "BR", "mexico": "MX", "argentina": "AR", "colombia": "CO", "chile": "CL", "south africa": "ZA",
    "nigeria": "NG", "kenya": "KE", "egypt": "EG", "turkey": "TR", "türkiye": "TR", "ukraine": "UA",
}

CITIES = {
    "london": "GB", "manchester": "GB", "edinburgh": "GB", "glasgow": "GB", "cardiff": "GB", "bristol": "GB",
    "birmingham": "GB", "leeds": "GB", "cambridge, uk": "GB", "oxford": "GB", "belfast": "GB", "nottingham": "GB",
    "sheffield": "GB", "liverpool": "GB", "newcastle": "GB", "brighton": "GB", "southampton": "GB", "york": "GB",
    "swansea": "GB", "guildford": "GB", "reading": "GB", "coventry": "GB", "exeter": "GB", "bath": "GB",
    "new york": "US", "nyc": "US", "san francisco": "US", "seattle": "US", "boston": "US", "chicago": "US",
    "los angeles": "US", "austin": "US", "denver": "US", "washington, dc": "US", "washington dc": "US",
    "atlanta": "US", "miami": "US", "palo alto": "US", "mountain view": "US", "menlo park": "US", "san jose": "US",
    "sunnyvale": "US", "redmond": "US", "pittsburgh": "US", "philadelphia": "US", "portland": "US", "dallas": "US",
    "houston": "US", "san diego": "US", "salt lake city": "US", "raleigh": "US", "nashville": "US", "phoenix": "US",
    "toronto": "CA", "vancouver": "CA", "montreal": "CA", "montréal": "CA", "ottawa": "CA", "calgary": "CA",
    "waterloo": "CA", "dublin": "IE", "cork": "IE", "galway": "IE", "amsterdam": "NL", "rotterdam": "NL",
    "the hague": "NL", "utrecht": "NL", "eindhoven": "NL", "leiden": "NL", "groningen": "NL", "delft": "NL",
    "berlin": "DE", "munich": "DE", "münchen": "DE", "hamburg": "DE", "frankfurt": "DE", "cologne": "DE",
    "köln": "DE", "stuttgart": "DE", "paris": "FR", "lyon": "FR", "madrid": "ES", "barcelona": "ES",
    "lisbon": "PT", "porto": "PT", "milan": "IT", "rome": "IT", "brussels": "BE", "zurich": "CH", "zürich": "CH",
    "geneva": "CH", "vienna": "AT", "copenhagen": "DK", "aarhus": "DK", "stockholm": "SE", "oslo": "NO",
    "helsinki": "FI", "warsaw": "PL", "krakow": "PL", "kraków": "PL", "prague": "CZ", "tallinn": "EE",
    "athens": "GR", "budapest": "HU", "bucharest": "RO", "sydney": "AU", "melbourne": "AU", "brisbane": "AU",
    "auckland": "NZ", "tokyo": "JP", "seoul": "KR", "beijing": "CN", "shanghai": "CN", "shenzhen": "CN",
    "taipei": "TW", "bangalore": "IN", "bengaluru": "IN", "mumbai": "IN", "delhi": "IN", "new delhi": "IN",
    "gurgaon": "IN", "gurugram": "IN", "hyderabad": "IN", "pune": "IN", "chennai": "IN", "kolkata": "IN",
    "noida": "IN", "jakarta": "ID", "kuala lumpur": "MY", "manila": "PH", "bangkok": "TH", "tel aviv": "IL",
    "dubai": "AE", "abu dhabi": "AE", "são paulo": "BR", "sao paulo": "BR", "mexico city": "MX",
    "buenos aires": "AR", "bogotá": "CO", "bogota": "CO", "cape town": "ZA", "johannesburg": "ZA",
    "lagos": "NG", "nairobi": "KE", "istanbul": "TR", "macau": "MO", "macao": "MO",
    # media hubs and bureaux (BBC World Service, wire agencies)
    "riga": "LV", "vilnius": "LT", "abuja": "NG", "accra": "GH", "dakar": "SN", "kigali": "RW", "kampala": "UG", "addis ababa": "ET",
    "dar es salaam": "TZ", "kinshasa": "CD", "harare": "ZW", "lusaka": "ZM", "cairo": "EG", "beirut": "LB", "amman": "JO",
    "baghdad": "IQ", "erbil": "IQ", "tehran": "IR", "kabul": "AF", "islamabad": "PK", "karachi": "PK", "lahore": "PK", "dhaka": "BD",
    "kathmandu": "NP", "colombo": "LK", "yangon": "MM", "hanoi": "VN", "ho chi minh city": "VN", "phnom penh": "KH", "doha": "QA",
    "riyadh": "SA", "jeddah": "SA", "muscat": "OM", "kuwait city": "KW", "manama": "BH", "ankara": "TR", "tbilisi": "GE", "yerevan": "AM",
    "baku": "AZ", "tashkent": "UZ", "almaty": "KZ", "astana": "KZ", "bishkek": "KG", "dushanbe": "TJ", "kyiv": "UA", "kiev": "UA",
    "lviv": "UA", "chisinau": "MD", "minsk": "BY", "moscow": "RU", "belgrade": "RS", "sarajevo": "BA", "skopje": "MK", "tirana": "AL",
    "sofia": "BG", "zagreb": "HR", "ljubljana": "SI", "bratislava": "SK", "valletta": "MT", "nicosia": "CY", "bern": "CH", "basel": "CH",
    "lausanne": "CH", "bagnolet": "FR", "marseille": "FR", "toulouse": "FR", "bordeaux": "FR", "lille": "FR", "strasbourg": "FR",
    "düsseldorf": "DE", "dusseldorf": "DE", "leipzig": "DE", "dresden": "DE", "bonn": "DE", "gothenburg": "SE", "malmö": "SE",
    "bergen": "NO", "antwerp": "BE", "ghent": "BE", "leuven": "BE", "haarlem": "NL", "nijmegen": "NL", "maastricht": "NL",
    "tilburg": "NL", "arnhem": "NL", "wageningen": "NL", "enschede": "NL", "limerick": "IE", "canberra": "AU", "perth": "AU",
    "adelaide": "AU", "wellington": "NZ", "osaka": "JP", "busan": "KR", "guangzhou": "CN", "ahmedabad": "IN", "jaipur": "IN",
    "lucknow": "IN", "kochi": "IN", "guwahati": "IN", "chandigarh": "IN", "lima": "PE", "santiago": "CL", "quito": "EC",
    "caracas": "VE", "havana": "CU", "montevideo": "UY", "rio de janeiro": "BR", "brasília": "BR", "brasilia": "BR",
    "johannesburg": "ZA", "windhoek": "NA", "gaborone": "BW", "maputo": "MZ", "juba": "SS", "khartoum": "SD", "mogadishu": "SO",
    "tunis": "TN", "algiers": "DZ", "rabat": "MA", "casablanca": "MA", "abidjan": "CI", "freetown": "SL", "monrovia": "LR",
    "yaoundé": "CM", "douala": "CM", "luanda": "AO", "ramallah": "PS", "gaza": "PS",
    "salford": "GB", "media city": "GB", "mediacityuk": "GB", "plymouth": "GB", "hull": "GB", "milton keynes": "GB", "norwich": "GB",
    "aberdeen": "GB", "dundee": "GB", "inverness": "GB", "derry": "GB", "londonderry": "GB", "leicester": "GB", "bournemouth": "GB",
    "canary wharf": "GB", "westminster": "GB", "euston": "GB", "stratford": "GB", "wolverhampton": "GB", "stoke": "GB",
}
REGION_ONLY = {"jerusalem": "Other"}       # places whose country the radar shouldn't decide

US_STATES = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY",
             "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND",
             "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"}
CA_PROVINCES = {"ON", "BC", "QC", "AB", "MB", "SK", "NS", "NB", "NL", "PE"}

REMOTE_RX = re.compile(r"\bremote\b|\banywhere\b|\bwork(ing)? from home\b|\bwfh\b|\bhome[- ]based\b|\bhomeworking\b|\bdistributed\b|"
                       r"\bvirtual (internship|role|position)\b|\bonline internship\b|\btelecommut", re.I)
_word = lambda w: re.compile(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", re.I)
_COUNTRY_RX = sorted(((k, v, _word(k)) for k, v in COUNTRIES.items()), key=lambda x: -len(x[0]))
_CITY_RX = sorted(((k, v, _word(k)) for k, v in CITIES.items()), key=lambda x: -len(x[0]))


def region_of(cc):
    if cc == "GB":
        return "UK"
    if cc in EU_EEA:
        return "EU"
    if cc == "US":
        return "US"
    if cc == "CA":
        return "Canada"
    if cc in APAC:
        return "Asia-Pacific"
    return "Other" if cc else ""


_SHORT = [(k, v) for k, v in COUNTRIES.items() if len(k) <= 4 and k.replace(".", "").isalpha()]
_LONG = [(k, v, rx) for k, v, rx in _COUNTRY_RX if (k, v) not in _SHORT]


def parse_location(text, default_country=""):
    """Return (country_code, region, remote). Order: US state / Canadian province codes, country names,
    known cities, short codes in capitals (UK, US, GB), any trailing ISO code (', NG'), then the source's default.
    A known city beats a short code, so BBC's 'Riga, GB' is Latvia."""
    t = (text or "").strip()
    remote = bool(REMOTE_RX.search(t))
    cc = ""
    m = re.search(r",\s*([A-Z]{2})\b(?!\w)", t)
    if m and m.group(1) in CA_PROVINCES and m.group(1) not in ("NL",):
        cc = "CA"
    elif m and m.group(1) in US_STATES and not re.search(r"\bcanada\b", t, re.I) and m.group(1) not in ("GB",):
        cc = "US"
    if not cc:
        for name, code, rx in _LONG:
            if rx.search(t):
                cc = code
                break
    if not cc:
        for name, code, rx in _CITY_RX:
            if rx.search(t):
                cc = code
                break
    if not cc:
        for name, code in sorted(_SHORT, key=lambda x: -len(x[0])):
            if re.search(r"(?<![A-Za-z])" + re.escape(name.upper()) + r"(?![A-Za-z])", t):
                cc = code
                break
    if not cc:
        m = re.search(r"(?:,|\(|\s)\s*([A-Z]{2})\s*\)?\s*$", t)
        if m and m.group(1) in ISO2:
            cc = m.group(1)
    if not cc:
        for name, region in REGION_ONLY.items():
            if _word(name).search(t):
                return "", region, remote
    if not cc and not (remote and re.search(r"\b(anywhere|worldwide|global(ly)?|international)\b", t, re.I)):
        cc = default_country or ""          # 'Anywhere (Remote)' isn't tied to the board's country
    return cc, region_of(cc), remote


def flag(cc):
    """Emoji flag for a two-letter country code."""
    if not cc or len(cc) != 2 or not cc.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in cc.upper())
