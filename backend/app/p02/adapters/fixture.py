from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .base import SourceAdapter
from ..contracts import (
    ComplaintRecord,
    ERROR_CODE_EMPTY_RESULT,
    ERROR_CODE_INVALID_PAYLOAD,
    ERROR_CODE_SOURCE_UNAVAILABLE,
    SourceCollectionError,
    normalize_text,
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    collapsed = _SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return collapsed or "query"


class FixtureSourceAdapter(SourceAdapter):
    supports_live = False

    def __init__(self, fixture_root: Path) -> None:
        self.fixture_root = fixture_root

    def _fixture_path_for_query(self, query: str) -> Path:
        return self.fixture_root / f"{_slugify(query)}.json"

    async def collect(self, query: str, limit: int) -> list[ComplaintRecord]:
        if limit < 1:
            raise ValueError("limit must be >= 1")

        fixture_path = self._fixture_path_for_query(query)
        if not fixture_path.exists():
            raise SourceCollectionError(
                ERROR_CODE_SOURCE_UNAVAILABLE,
                f"fixture data for query '{query}' is unavailable",
            )

        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        fixture_query = str(payload.get("query", "")).strip().lower()
        requested_query = query.strip().lower()
        if fixture_query != requested_query:
            raise SourceCollectionError(
                ERROR_CODE_EMPTY_RESULT,
                f"fixture for {self.source_name} does not contain query '{query}'",
            )

        source_items = payload.get("sources", {}).get(self.source_name)
        if not isinstance(source_items, list):
            raise SourceCollectionError(
                ERROR_CODE_SOURCE_UNAVAILABLE,
                f"fixture data for {self.source_name} is unavailable",
            )

        records: list[ComplaintRecord] = []
        for index, item in enumerate(source_items[:limit], start=1):
            if not isinstance(item, dict):
                raise SourceCollectionError(
                    ERROR_CODE_INVALID_PAYLOAD,
                    f"fixture payload for {self.source_name} must be a list of objects",
                )
            records.append(self._normalize_item(query=query, raw=item, index=index))

        if not records:
            raise SourceCollectionError(
                ERROR_CODE_EMPTY_RESULT,
                f"{self.source_name} returned no complaint records for '{query}'",
            )
        return records

    def _record_id(self, query: str, index: int) -> str:
        return f"cmp_{self.source_name}_{_slugify(query)}_{index:03d}"

    def _normalize_item(self, query: str, raw: dict[str, Any], index: int) -> ComplaintRecord:
        raise NotImplementedError


class GooglePlayFixtureAdapter(FixtureSourceAdapter):
    source_name = "google-play"

    def _normalize_item(self, query: str, raw: dict[str, Any], index: int) -> ComplaintRecord:
        try:
            title = str(raw["review_title"]).strip()
            body = str(raw["review_body"]).strip()
            app_name = str(raw["app_name"]).strip()
            rating = int(raw["rating"])
            source_url = str(raw["review_url"]).strip()
            created_at = str(raw["reviewed_at"]).strip()
        except KeyError as error:
            raise SourceCollectionError(
                ERROR_CODE_INVALID_PAYLOAD,
                f"google-play fixture is missing field: {error.args[0]}",
            ) from error

        return ComplaintRecord(
            id=self._record_id(query, index),
            source=self.source_name,
            source_url=source_url,
            app_or_topic=app_name,
            rating_or_signal=f"rating:{rating}/5",
            created_at=created_at,
            title=title,
            body=body,
            normalized_text=normalize_text(f"{title} {body}"),
            metadata={"region": raw.get("region", "global")},
        )


class RedditFixtureAdapter(FixtureSourceAdapter):
    source_name = "reddit"

    def _normalize_item(self, query: str, raw: dict[str, Any], index: int) -> ComplaintRecord:
        try:
            title = str(raw["title"]).strip()
            body = str(raw["body"]).strip()
            topic = str(raw["topic"]).strip()
            score = int(raw["score"])
            source_url = str(raw["permalink"]).strip()
            created_at = str(raw["created_at"]).strip()
        except KeyError as error:
            raise SourceCollectionError(
                ERROR_CODE_INVALID_PAYLOAD,
                f"reddit fixture is missing field: {error.args[0]}",
            ) from error

        return ComplaintRecord(
            id=self._record_id(query, index),
            source=self.source_name,
            source_url=source_url,
            app_or_topic=topic,
            rating_or_signal=f"score:{score}",
            created_at=created_at,
            title=title,
            body=body,
            normalized_text=normalize_text(f"{title} {body}"),
            metadata={"subreddit": raw.get("subreddit", "unknown")},
        )


class HnAlgoliaFixtureAdapter(FixtureSourceAdapter):
    source_name = "hn-algolia"

    def _normalize_item(self, query: str, raw: dict[str, Any], index: int) -> ComplaintRecord:
        try:
            title = str(raw["title"]).strip()
            body = str(raw["comment_text"]).strip()
            topic = str(raw["topic"]).strip()
            points = int(raw["points"])
            source_url = str(raw["source_url"]).strip()
            created_at = str(raw["created_at"]).strip()
        except KeyError as error:
            raise SourceCollectionError(
                ERROR_CODE_INVALID_PAYLOAD,
                f"hn-algolia fixture is missing field: {error.args[0]}",
            ) from error

        return ComplaintRecord(
            id=self._record_id(query, index),
            source=self.source_name,
            source_url=source_url,
            app_or_topic=topic,
            rating_or_signal=f"points:{points}",
            created_at=created_at,
            title=title,
            body=body,
            normalized_text=normalize_text(f"{title} {body}"),
            metadata={"author": raw.get("author", "unknown")},
        )


def build_fixture_adapters(project_root: Path) -> dict[str, SourceAdapter]:
    fixture_root = project_root / "fixtures" / "p02"
    return {
        "google-play": GooglePlayFixtureAdapter(fixture_root),
        "reddit": RedditFixtureAdapter(fixture_root),
        "hn-algolia": HnAlgoliaFixtureAdapter(fixture_root),
    }
