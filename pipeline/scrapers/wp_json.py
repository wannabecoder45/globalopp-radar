"""Wp Json opportunity source."""


import requests


def fetch(ctx, src):
    """A WordPress site's vacancy posts through its public REST API (NordMedia network: 'vacant positions' in media and
    communication research across the Nordic countries)."""
    last, rows, base = None, None, ""
    for base in src["bases"]:
        url = f"{base}/wp-json/wp/v2/{src['post_type']}?per_page={src.get('per_page', 40)}"
        try:
            if not ctx.robots_ok(url):
                raise RuntimeError("robots.txt disallows this page")
            rows = ctx.polite_get(url).json()
            break
        except requests.exceptions.ProxyError:
            raise
        except Exception as e:
            last = e
    if rows is None:
        raise last or RuntimeError("no answer from the API")
    names = {}
    if src.get("taxonomy"):
        try:
            names = {x["id"]: x["name"] for x in ctx.polite_get(f"{base}/wp-json/wp/v2/{src['taxonomy']}?per_page=100").json()}
        except requests.exceptions.ProxyError:
            raise
        except Exception:
            pass
    out = ctx.wp_items(src, rows, names)
    if not out:
        raise RuntimeError("the API answered but listed no posts")
    return url, out
