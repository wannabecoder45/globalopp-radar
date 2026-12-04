"""A named call for applications on the organisation's own site."""

import re

from .common import new_item
from .structured import read

APPLY = re.compile(
    r"\b(?:apply (?:now|here|for (?:a|this) grant)|apply online|submit (?:a|your) (?:proposal|application)|"
    r"applications? (?:are |is )?(?:now )?open|accept(?:s|ing) applications|"
    r"ongoing applications?|rolling (?:basis|applications?|deadlines?|submissions?))\b", re.I
)
ROLLING = re.compile(r"\b(?:rolling (?:basis|applications?|deadlines?|submissions?)|"
                                 r"no (?:application )?deadline|apply at any time)\b", re.I)


def fetch(ctx, src):
    url = src["url"]
    page = read(ctx, url)
    text = page["text"]
    deadline = ctx.deadline_in(text)
    state = ctx.programme_status(text)
    if state["status"] in {"upcoming", "closed"}:
        return url, []
    if not deadline:
        deadline = state.get("deadline") or ""
    if not deadline and not (ROLLING.search(text) and APPLY.search(text)):
        return url, []
    return url, [new_item(src, src["title"], url, text=text, location=src.get("location", ""),
                          deadline=deadline)]
