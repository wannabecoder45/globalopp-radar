"""Adzuna opportunity source."""


import os
import requests
from .common import money, new_item, text_of


def fetch(ctx, src):
    app_id, key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not (app_id and key):
        raise ctx.NotConfigured("needs a free key: add the ADZUNA_APP_ID and ADZUNA_APP_KEY secrets (see README)")
    cc = src["country"]
    cur = {"gb": "GBP", "nl": "EUR", "de": "EUR", "fr": "EUR", "ie": "EUR", "us": "USD"}.get(cc, "")
    out, errors = [], 0
    for term in src["terms"]:
        url = f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1"
        try:
            r = ctx.polite_get(url, params={"app_id": app_id, "app_key": key, "what_phrase": term, "results_per_page": 50,
                                        "max_days_old": 14, "content-type": "application/json"})
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            errors += 1
            continue
        for j in r.json().get("results", []):
            real = str(j.get("salary_is_predicted", "0")) == "0" and j.get("salary_min")
            sal = money(cur, j["salary_min"], j.get("salary_max"), "a year") if real else ""
            out.append(new_item(src, j.get("title"), j.get("redirect_url"), org=(j.get("company") or {}).get("display_name", ""),
                                location=(j.get("location") or {}).get("display_name", ""), text=text_of(j.get("description", "")),
                                posted=j.get("created"), salary=sal, team=(j.get("category") or {}).get("label", ""),
                                salary_min=j.get("salary_min") if real else None, salary_max=j.get("salary_max") if real else None,
                                default_country=cc.upper()))
    if errors == len(src["terms"]):
        raise RuntimeError("every Adzuna request failed (check the keys or the daily quota)")
    return "https://api.adzuna.com/v1/api/jobs/" + cc, out
