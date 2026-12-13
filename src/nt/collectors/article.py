import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from nt.models import RawItem

MIN_CHARS = 200


def _robots_for(client: httpx.Client, base: str, user_agent: str) -> RobotFileParser:
    rp = RobotFileParser()
    try:
        resp = client.get(f"{base}/robots.txt", headers={"User-Agent": user_agent}, timeout=10,
                          follow_redirects=True)
    except httpx.HTTPError:
        rp.disallow_all = True
        return rp
    if resp.status_code in (401, 403):
        rp.disallow_all = True
    elif resp.status_code >= 400:
        rp.allow_all = True
    else:
        rp.parse(resp.text.splitlines())
    return rp


def enrich_bodies(client: httpx.Client, items: list[RawItem], user_agent: str = "nt-research-bot/0.1",
                  max_chars: int = 20000, pause: float = 0.5) -> list[RawItem]:
    robots: dict[str, RobotFileParser] = {}
    out = []
    for it in items:
        body = None
        try:
            parts = urlsplit(it.url)
            base = f"{parts.scheme}://{parts.netloc}"
            if base not in robots:
                robots[base] = _robots_for(client, base, user_agent)
            allowed = robots[base].can_fetch(user_agent, it.url)
        except Exception:
            allowed = False
        if allowed:
            try:
                resp = client.get(it.url, headers={"User-Agent": user_agent}, timeout=10, follow_redirects=True)
                if resp.status_code == 200:
                    text = trafilatura.extract(resp.text) or ""
                    if len(text) >= MIN_CHARS:
                        body = text[:max_chars]
            except Exception:  # any per-article failure must not drop the batch
                pass
            if pause:
                time.sleep(pause)
        out.append(it.model_copy(update={"body": body, "has_full_text": body is not None}))
    return out
