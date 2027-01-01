"""Exact-date news ingestion from The Guardian Open Platform API with raw + processed caching."""

from __future__ import annotations

import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from .logging_utils import atomic_write_json, read_json
from .models import Article, Topic

load_dotenv()

GUARDIAN_SEARCH_URL = "https://content.guardianapis.com/search"

SPORTS_SECTIONS = {"sport", "football", "cricket"}
ENTERTAINMENT_SECTIONS = {
    "film",
    "music",
    "culture",
    "tv-and-radio",
    "stage",
    "books",
    "games",
    "artanddesign",
}
CURRENT_AFFAIRS_SECTIONS = {
    "politics",
    "business",
    "technology",
    "world",
    "us-news",
    "uk-news",
    "australia-news",
    "money",
    "economics",
    "science",
    "environment",
}


def map_section_to_topic(section_id: str, section_name: str = "") -> Topic:
    """Deterministically map Guardian section metadata to assignment topics."""
    sid = (section_id or "").strip().lower()
    sname = (section_name or "").strip().lower()
    if sid in SPORTS_SECTIONS or any(k in sname for k in ("sport", "football", "cricket")):
        return "sports"
    if sid in ENTERTAINMENT_SECTIONS or any(
        k in sname for k in ("film", "music", "culture", "television", "stage", "celebrity")
    ):
        return "entertainment"
    if sid in CURRENT_AFFAIRS_SECTIONS or any(
        k in sname for k in ("politic", "business", "tech", "world", "econom", "finance")
    ):
        return "current_affairs"
    return "other"


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def normalize_guardian_results(
    raw_payload: dict[str, Any],
    target_date: str,
) -> list[Article]:
    """Normalize Guardian API payload into Articles, strictly rejecting date mismatches."""
    date.fromisoformat(target_date)
    results = raw_payload.get("response", {}).get("results", [])
    articles: list[Article] = []
    seen_urls: set[str] = set()

    for item in results:
        pub_raw = str(item.get("webPublicationDate", "")).strip()
        pub_date = pub_raw[:10]
        if pub_date != target_date:
            continue

        url = str(item.get("webUrl", "")).strip()
        title = _clean_text(str(item.get("webTitle", "")))
        if not url.startswith("http") or not title or url in seen_urls:
            continue

        fields = item.get("fields") or {}
        body = _clean_text(str(fields.get("bodyText") or fields.get("trailText") or ""))
        if len(body) < 80:
            # Skip near-empty stubs/galleries that cannot ground full-article clues
            continue

        section_id = str(item.get("sectionId", ""))
        section_name = str(item.get("sectionName", ""))
        topic = map_section_to_topic(section_id, section_name)

        seen_urls.add(url)
        articles.append(
            Article(
                id=str(item.get("id") or url),
                title=title,
                url=url,
                published_date=pub_date,
                section=section_name or section_id or "unknown",
                topic=topic,
                body_text=body,
                source_provider="guardian",
            )
        )
    return articles


def fetch_guardian_for_date(
    target_date: str,
    *,
    api_key: str | None = None,
    page_size: int = 40,
    max_pages: int = 2,
    timeout: float = 20.0,
) -> tuple[dict[str, Any], list[Article]]:
    """Fetch exact-date news articles from The Guardian Open Platform API."""
    date.fromisoformat(target_date)
    key = api_key or os.getenv("GUARDIAN_API_KEY") or "test"

    combined_results: list[dict[str, Any]] = []
    last_envelope: dict[str, Any] = {}

    with httpx.Client(timeout=timeout) as client:
        for page in range(1, max_pages + 1):
            params = {
                "from-date": target_date,
                "to-date": target_date,
                "order-by": "newest",
                "page-size": page_size,
                "page": page,
                "show-fields": "bodyText,trailText",
                "api-key": key,
            }
            resp = client.get(GUARDIAN_SEARCH_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()
            last_envelope = payload
            response_obj = payload.get("response", {})
            results = response_obj.get("results", [])
            combined_results.extend(results)
            if page >= int(response_obj.get("pages", 1)):
                break

    merged_raw = {
        "response": {
            "status": last_envelope.get("response", {}).get("status", "ok"),
            "target_date": target_date,
            "total": last_envelope.get("response", {}).get("total", len(combined_results)),
            "results": combined_results,
        }
    }
    articles = normalize_guardian_results(merged_raw, target_date)
    return merged_raw, articles


def load_or_fetch_news(
    target_date: str,
    *,
    raw_dir: Path = Path("data/raw_news"),
    processed_dir: Path = Path("data/processed_news"),
    force_refresh: bool = False,
    page_size: int = 40,
    max_pages: int = 2,
) -> list[Article]:
    """Load cached processed articles for `target_date`, or fetch and cache raw + processed."""
    date.fromisoformat(target_date)
    raw_path = raw_dir / f"{target_date}.json"
    proc_path = processed_dir / f"{target_date}.json"

    if proc_path.exists() and not force_refresh:
        data = read_json(proc_path)
        articles = [Article.model_validate(item) for item in data]
        for a in articles:
            if a.published_date != target_date:
                raise ValueError(
                    f"Cached article {a.id} has date {a.published_date} != {target_date}"
                )
        return articles

    merged_raw, articles = fetch_guardian_for_date(
        target_date,
        page_size=page_size,
        max_pages=max_pages,
    )
    atomic_write_json(raw_path, merged_raw)
    atomic_write_json(proc_path, [a.model_dump() for a in articles])
    return articles


def summarize_news_coverage(articles: list[Article], target_date: str) -> dict[str, Any]:
    """Return coverage diagnostics for verifying Guardian date quality before running."""
    counts = Counter(a.topic for a in articles)
    avg_body = (
        round(sum(len(a.body_text) for a in articles) / len(articles), 1)
        if articles
        else 0.0
    )
    return {
        "date": target_date,
        "total_articles": len(articles),
        "by_topic": {
            "sports": counts.get("sports", 0),
            "entertainment": counts.get("entertainment", 0),
            "current_affairs": counts.get("current_affairs", 0),
            "other": counts.get("other", 0),
        },
        "avg_body_chars": avg_body,
        "all_dates_exact": all(a.published_date == target_date for a in articles),
    }
