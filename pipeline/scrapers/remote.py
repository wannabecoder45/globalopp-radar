"""Remote opportunity source."""


import re
from . import himalayas, jobicy, remotive, remoteok, workingnomads
from .common import new_item, one_line


PROVIDERS = {module.__name__.rsplit(".", 1)[-1]: module for module in (himalayas, jobicy, remotive, remoteok, workingnomads)}


def fetch(ctx, src):
    """Remote job boards with free public feeds (credited and linked back on every listing): Himalayas, Remotive, Remote OK,
    Jobicy, Working Nomads. Only internships, traineeships and fellowships that someone in the UK may take are kept."""
    out = []
    roles = re.compile(src["roles_regex"], re.I) if src.get("roles_regex") else None

    def add(title, link, org, where, text, posted, intern_type=False, salary=""):
        if not (intern_type or ctx.INTERNISH_RX.search(title or "") or (roles and roles.search(title or ""))):
            return
        if not ctx.remote_geo_ok(where):
            return
        out.append(new_item(src, title, link, org=org, location=f"Remote ({one_line(where, 60)})" if where else "Remote",
                            text=text, posted=posted, salary=salary, category_hint="internship" if intern_type and not ctx.INTERNISH_RX.search(title or "") else None))

    provider = PROVIDERS.get(src["provider"])
    if provider is None:
        raise ValueError(f"unknown remote provider {src['provider']}")
    return provider.fetch(ctx, src, add), out
