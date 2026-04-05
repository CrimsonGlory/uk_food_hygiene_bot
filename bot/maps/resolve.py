"""Resolve short Google Maps URLs to a final URL (single hop, follow redirects)."""

from __future__ import annotations

import httpx

# Domains that commonly appear on shared short links
_SHORT_HOSTS = (
    "goo.gl",
    "maps.app.goo.gl",
    "g.co",
)


def looks_like_short_maps_url(url: str) -> bool:
    u = url.lower()
    return any(h in u for h in _SHORT_HOSTS) and "http" in u


async def resolve_maps_url_async(client: httpx.AsyncClient, url: str) -> str:
    """
    If URL is a known short host, GET with redirects to capture the final URL.
    Otherwise return the original string trimmed.
    """
    u = url.strip()
    if not u:
        return u
    if not looks_like_short_maps_url(u):
        return u
    resp = await client.get(u, follow_redirects=True)
    resp.raise_for_status()
    return str(resp.url)


def resolve_maps_url_sync(url: str, timeout: float = 15.0) -> str:
    u = url.strip()
    if not u or not looks_like_short_maps_url(u):
        return u
    with httpx.Client(follow_redirects=True, timeout=timeout) as client:
        resp = client.get(u)
        resp.raise_for_status()
        return str(resp.url)
