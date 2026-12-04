"""Oracle Hcm opportunity source."""


from urllib.parse import quote
import requests
from .common import new_item, text_of


def fetch(ctx, src):
    """Oracle Recruiting Cloud career sites (the Guardian; UNDP and other UN agencies on 'Quantum'): the public REST API
    the candidate site itself calls. Lists every posting (or one search per keyword) and reads the full advert for
    roles whose title fits the profile."""
    host, site = src["host"], src.get("site", "CX_1")
    api = f"https://{host}/hcmRestApi/resources/latest"
    hdrs = {"Accept": "application/json"}
    rows, seen = [], set()
    for kw in src.get("searches") or [""]:
        offset = 0
        while offset < src.get("max_jobs", 400):
            finder = f"findReqs;siteNumber={site},limit=50,offset={offset},sortBy=POSTING_DATES_DESC"
            if kw:
                finder += ',keyword="' + quote(kw) + '"'
            data = ctx.polite_get(f"{api}/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations&finder={finder}",
                              headers=hdrs).json()
            block = (data.get("items") or [{}])[0]
            page = block.get("requisitionList") or []
            rows += [r for r in page if r.get("Id") not in seen]
            seen.update(r.get("Id") for r in page)
            offset += 50
            if len(page) < 50 or offset >= int(block.get("TotalJobsCount") or 0):
                break
    out, budget = [], src.get("detail_limit", 60)
    for r in rows:
        title, rid = r.get("Title") or "", r.get("Id")
        if not title or not rid:
            continue
        where = r.get("PrimaryLocation") or ""
        if "remote" in str(r.get("WorkplaceType") or r.get("WorkplaceTypeCode") or "").lower():
            where += " (Remote)"
        text = text_of(r.get("ShortDescriptionStr") or "")
        if budget > 0 and ctx.worth_reading(title):
            budget -= 1
            try:
                d = (ctx.polite_get(f'{api}/recruitingCEJobRequisitionDetails?onlyData=true&expand=all&finder=ById;Id="{rid}",siteNumber={site}',
                                headers=hdrs, tries=2).json().get("items") or [{}])[0]
                parts = [d.get(k) or "" for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr",
                                                  "CorporateDescriptionStr", "OrganizationDescriptionStr")]
                text = text_of("\n".join(p for p in parts if p)) or text
                where = d.get("PrimaryLocation") or where
            except requests.exceptions.ProxyError:
                raise
            except Exception:
                pass
        out.append(new_item(src, title, f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{rid}", org=src.get("org", ""),
                            location=where, text=text, posted=r.get("PostedDate") or r.get("ExternalPostedStartDate"),
                            team=r.get("JobFamily") or r.get("Organization") or ""))
    src["_diag"] = f"listed {len(rows)} postings"
    return f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/requisitions", out
