"""Optional live web search for the contemporary knowledge layer (Layer B).
Disabled unless WEB_SEARCH_PROVIDER=tavily and TAVILY_API_KEY are set."""
from __future__ import annotations

import logging

import httpx

from app.core.config import Settings

log = logging.getLogger(__name__)


async def web_search(s: Settings, query: str, max_results: int = 3) -> list[dict]:
    if s.web_search_provider != "tavily" or not s.tavily_api_key:
        return []
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post("https://api.tavily.com/search", json={
                "api_key": s.tavily_api_key, "query": query, "max_results": max_results,
                "search_depth": "basic", "include_answer": False})
            r.raise_for_status()
            return [{"title": x.get("title"), "url": x.get("url"), "content": x.get("content", "")}
                    for x in r.json().get("results", [])]
    except Exception as e:  # web search is best-effort; never break the chat
        log.warning("Web search failed: %s", e)
        return []
