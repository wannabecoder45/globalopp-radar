"""Lever opportunity source."""


import re
import requests
from .common import money, new_item, text_of


def fetch(ctx, src):
    last = None
    for h in ("https://api.lever.co", "https://api.eu.lever.co"):
        url = f"{h}/v0/postings/{src['slug']}?mode=json"
        try:
            data = ctx.polite_get(url, tries=2).json()
            out = []
            for j in data:
                c = j.get("categories") or {}
                sal, sr = "", j.get("salaryRange") or {}
                if sr.get("min"):
                    per = ("per " + re.sub(r"^per-|-(salary|wage)$", "", sr["interval"]).replace("-", " ")) if sr.get("interval") else ""
                    sal = money(sr.get("currency", "USD"), sr["min"], sr.get("max"), per)
                body = j.get("descriptionPlain") or text_of(j.get("description", ""))
                for lst in j.get("lists") or []:
                    body += f"\n\n{lst.get('text', '')}\n" + text_of(lst.get("content", ""))
                body += "\n\n" + (j.get("additionalPlain") or "")
                locs = c.get("allLocations") or [c.get("location", "")]
                loc = " / ".join(l for l in locs if l) + (" (Remote)" if (j.get("workplaceType") or "").lower() == "remote" else "")
                out.append(new_item(src, j.get("text"), j.get("hostedUrl"), location=loc, text=body.strip(), posted=j.get("createdAt"),
                                    salary=sal, team=c.get("team") or c.get("department") or ""))
            return url, out
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            last = e
    raise last
