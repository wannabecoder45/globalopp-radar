"""Location parsing: free-text job locations -> ISO country code, region, remote flag."""
import re

REGIONS = ["UK", "EU", "US", "Canada", "Asia-Pacific", "Remote", "Other"]

EU_EEA = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT",
          "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "NO", "IS", "LI", "CH"}
APAC = {"AU", "NZ", "SG", "JP", "KR", "CN", "HK", "TW", "IN", "ID", "MY", "PH", "TH", "VN", "BD", "LK", "PK"}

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
    "lagos": "NG", "nairobi": "KE", "istanbul": "TR",
}

US_STATES = {"AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY",
             "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND",
             "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC"}
CA_PROVINCES = {"ON", "BC", "QC", "AB", "MB", "SK", "NS", "NB", "NL", "PE"}

REMOTE_RX = re.compile(r"\bremote\b|\banywhere\b|\bwork from home\b|\bdistributed\b", re.I)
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


def parse_location(text, default_country=""):
    """Return (country_code, region, remote)."""
    t = (text or "").strip()
    remote = bool(REMOTE_RX.search(t))
    cc = ""
    # "City, ST" (US state) or "City, ON" (Canadian province)
    m = re.search(r",\s*([A-Z]{2})\b(?!\w)", t)
    if m and m.group(1) in CA_PROVINCES and m.group(1) not in ("NL",):
        cc = "CA"
    elif m and m.group(1) in US_STATES and not re.search(r"\bcanada\b", t, re.I):
        cc = "US"
    if not cc:
        for name, code, rx in _COUNTRY_RX:
            # two-letter words like "us"/"uk" only count when written in capitals
            if len(name) <= 3 and name.replace(".", "").isalpha():
                if re.search(r"(?<![A-Za-z])" + re.escape(name.upper()) + r"(?![A-Za-z])", t):
                    cc = code
                    break
                continue
            if rx.search(t):
                cc = code
                break
    if not cc:
        for name, code, rx in _CITY_RX:
            if rx.search(t):
                cc = code
                break
    if not cc:
        cc = default_country or ""
    return cc, region_of(cc), remote


def flag(cc):
    """Emoji flag for a two-letter country code."""
    if not cc or len(cc) != 2 or not cc.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in cc.upper())
