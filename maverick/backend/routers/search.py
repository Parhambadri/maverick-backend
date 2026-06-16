"""
search/search.py — Web Search Router
======================================
Uses DuckDuckGo Instant Answer API (free, no key needed).
Returns text results + image results (royalty-free / CC via Wikimedia).
"""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Query, HTTPException

router = APIRouter()

DDGO_SEARCH_URL  = "https://api.duckduckgo.com/"
DDGO_HTML_URL    = "https://html.duckduckgo.com/html/"
WIKIMEDIA_API    = "https://commons.wikimedia.org/w/api.php"


@router.get("/")
async def web_search(q: str = Query(..., description="Search query")):
    """
    Performs a DuckDuckGo search and returns abstract + related topics.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            DDGO_SEARCH_URL,
            params={"q": q, "format": "json", "no_redirect": 1, "no_html": 1},
        )
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="Search failed")
        data = resp.json()

    results = {
        "abstract": data.get("Abstract"),
        "abstract_url": data.get("AbstractURL"),
        "abstract_source": data.get("AbstractSource"),
        "image": data.get("Image"),
        "related": [
            {"text": t.get("Text"), "url": t.get("FirstURL")}
            for t in data.get("RelatedTopics", [])[:8]
            if t.get("Text")
        ],
        "answer": data.get("Answer"),
        "definition": data.get("Definition"),
    }
    return results


@router.get("/images")
async def search_images(q: str = Query(..., description="Image search query")):
    """
    Finds royalty-free images from Wikimedia Commons for the given query.
    All results are Creative Commons or public domain.
    """
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            WIKIMEDIA_API,
            params={
                "action": "query",
                "generator": "search",
                "gsrnamespace": 6,  # File namespace
                "gsrsearch": q,
                "gsrlimit": 8,
                "prop": "imageinfo",
                "iiprop": "url|extmetadata",
                "iiurlwidth": 800,
                "format": "json",
            },
        )
        data = resp.json()

    pages = data.get("query", {}).get("pages", {})
    images = []
    for page in pages.values():
        info = page.get("imageinfo", [{}])[0]
        meta = info.get("extmetadata", {})
        images.append({
            "title": page.get("title", "").replace("File:", ""),
            "url": info.get("thumburl") or info.get("url"),
            "description": meta.get("ImageDescription", {}).get("value", ""),
            "license": meta.get("License", {}).get("value", "unknown"),
            "author": meta.get("Artist", {}).get("value", ""),
        })

    return {"query": q, "count": len(images), "images": images}
