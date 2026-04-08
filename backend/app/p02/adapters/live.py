from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html import unescape
from typing import Any, Callable

from .base import SourceAdapter
from ..contracts import (
    ERROR_CODE_EMPTY_RESULT,
    ERROR_CODE_INVALID_PAYLOAD,
    ERROR_CODE_NETWORK_ERROR,
    ERROR_CODE_RATE_LIMITED,
    ERROR_CODE_SOURCE_UNAVAILABLE,
    ComplaintRecord,
    SourceCandidateDebug,
    SourceCollectResult,
    SourceCollectionError,
    normalize_text,
)

JSONFetcher = Callable[[str], dict[str, Any]]
TextFetcher = Callable[[str], str]

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_PLAY_APP_ID_RE = re.compile(r"/store/apps/details\?id=([^\"'&]+)")
_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")

_COMPLAINT_KEYWORDS = (
    "annoy",
    "broken",
    "can't",
    "cannot",
    "didn’t remind",
    "didn't remind",
    "difficult",
    "doesn't",
    "doesnt",
    "expensive",
    "fail",
    "failed",
    "forget",
    "frustrat",
    "hate",
    "issue",
    "lack",
    "missing",
    "overwhelmed",
    "pain",
    "paywall",
    "payment",
    "problem",
    "punish",
    "quit",
    "slow",
    "struggl",
    "suck",
    "too many",
    "too much",
)
_PRODUCT_KEYWORDS = (
    "app",
    "apps",
    "dashboard",
    "feature",
    "habit",
    "log",
    "logging",
    "mobile",
    "notification",
    "onboarding",
    "paywall",
    "reminder",
    "routine",
    "setup",
    "sign in",
    "streak",
    "subscription",
    "tap",
    "tracker",
    "tracking",
    "ui",
    "web",
)
_PROMO_KEYWORDS = (
    "built it",
    "connect with me",
    "download",
    "free template",
    "for my own use",
    "i created",
    "i'm building",
    "i built",
    "introducing",
    "i designed",
    "lifetime free",
    "play with it here",
    "promo",
    "sharing for free",
    "try it",
)
_QUESTION_PATTERNS = (
    "worked for you",
    "what do you use",
    "which habit trackers are effective",
    "looking for ideas",
)
_QUERY_ALIASES = {
    "routine tracker": (
        "daily routine app",
        "routine app",
        "daily routine tracker",
    ),
}


def _strip_html(value: str) -> str:
    without_tags = _HTML_TAG_RE.sub(" ", value)
    return _WHITESPACE_RE.sub(" ", unescape(without_tags)).strip()


def _iso_from_epoch(value: float | int) -> str:
    return datetime.fromtimestamp(float(value), tz=timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def _fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "NeedForge/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise SourceCollectionError(ERROR_CODE_RATE_LIMITED, f"rate limited by {url}", retryable=True) from error
        if error.code in {401, 403}:
            raise SourceCollectionError(
                ERROR_CODE_SOURCE_UNAVAILABLE,
                f"source refused public access for {url}",
            ) from error
        raise SourceCollectionError(
            ERROR_CODE_NETWORK_ERROR,
            f"http {error.code} while fetching {url}",
            retryable=error.code >= 500,
        ) from error
    except urllib.error.URLError as error:
        raise SourceCollectionError(
            ERROR_CODE_NETWORK_ERROR,
            f"network error while fetching {url}: {error.reason}",
            retryable=True,
        ) from error


def _fetch_json(url: str) -> dict[str, Any]:
    try:
        payload = json.loads(_fetch_text(url))
    except json.JSONDecodeError as error:
        raise SourceCollectionError(
            ERROR_CODE_INVALID_PAYLOAD,
            f"invalid json payload from {url}",
        ) from error
    if not isinstance(payload, dict):
        raise SourceCollectionError(ERROR_CODE_INVALID_PAYLOAD, f"unexpected payload shape from {url}")
    return payload


def _query_tokens(query: str) -> list[str]:
    return [token for token in normalize_text(query).split(" ") if token]


def _query_variants(query: str) -> list[str]:
    normalized_query = normalize_text(query)
    variants = [query]
    for alias in _QUERY_ALIASES.get(normalized_query, ()):
        if alias not in variants:
            variants.append(alias)
    return variants


def _match_score(query: str, text: str) -> int:
    haystack = normalize_text(text)
    tokens = _query_tokens(query)
    return sum(1 for token in tokens if token in haystack)


def _count_keyword_hits(text: str, keywords: tuple[str, ...]) -> int:
    return sum(1 for keyword in keywords if _keyword_present(text, keyword))


def _keyword_present(text: str, keyword: str) -> bool:
    if " " in keyword or "'" in keyword:
        return keyword in text
    if keyword.isalpha():
        return bool(re.search(rf"\b{re.escape(keyword)}\w*\b", text))
    return keyword in text


def _first_person_signal(text: str) -> int:
    return 1 if any(token in text for token in (" i ", " i've ", " i’m ", " i'm ", " my ")) else 0


def _topic_score(query: str, text: str, title: str) -> int:
    normalized_query = normalize_text(query)
    normalized_text = normalize_text(text)
    normalized_title = normalize_text(title)
    score = _match_score(query, normalized_text)
    if normalized_query and normalized_query in normalized_text:
        score += 4
    if normalized_query and normalized_query in normalized_title:
        score += 2
    query_words = _WORD_RE.findall(normalized_query)
    if len(query_words) >= 2:
        proximity_pattern = r".{0,24}".join(map(re.escape, query_words))
        if re.search(proximity_pattern, normalized_text):
            score += 2
    return score


def _candidate_scores(query: str, title: str, body: str) -> dict[str, int]:
    text = normalize_text(f"{title} {body}")
    topic = _topic_score(query, text, title)
    complaint = _count_keyword_hits(text, _COMPLAINT_KEYWORDS)
    if complaint and _first_person_signal(f" {text} "):
        complaint += 1
    product = _count_keyword_hits(text, _PRODUCT_KEYWORDS)
    promo_penalty = _count_keyword_hits(text, _PROMO_KEYWORDS)
    if any(pattern in text for pattern in _QUESTION_PATTERNS):
        promo_penalty += 1
    total = topic * 4 + complaint * 5 + product * 2 - promo_penalty * 4
    return {
        "topic_score": topic,
        "complaint_score": complaint,
        "product_signal_score": product,
        "promo_penalty": promo_penalty,
        "total_score": total,
    }


def _has_phrase_like_match(query: str, text: str) -> bool:
    normalized_text = normalize_text(text)
    normalized_query = normalize_text(query)
    if normalized_query and normalized_query in normalized_text:
        return True
    query_words = _WORD_RE.findall(normalized_query)
    if len(query_words) < 2:
        return bool(query_words and query_words[0] in normalized_text)
    pattern = r"\b" + r"\W{0,8}".join(map(re.escape, query_words)) + r"s?\b"
    return bool(re.search(pattern, normalized_text))


def _candidate_reasons(
    scores: dict[str, int],
    topic_min: int,
    complaint_min: int,
    total_min: int,
    *,
    require_phrase_match: bool = False,
    query: str = "",
    text: str = "",
) -> list[str]:
    reasons: list[str] = []
    if require_phrase_match and not _has_phrase_like_match(query, text):
        reasons.append("weak_phrase_match")
    if scores["topic_score"] < topic_min:
        reasons.append("weak_topic_match")
    if scores["complaint_score"] < complaint_min:
        reasons.append("weak_complaint_signal")
    if scores["total_score"] < total_min:
        reasons.append("low_total_score")
    if scores["promo_penalty"] > 0:
        reasons.append("promo_or_request_penalty")
    return reasons


def _body_excerpt(value: str, limit: int = 180) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", value).strip()
    return collapsed[:limit]


def _accepted_metadata(source: str, extra: dict[str, Any], scores: dict[str, int]) -> dict[str, Any]:
    return extra | {"live": True, "ranking": scores, "ranking_source": source}


def _debug_candidate_priority(candidate: SourceCandidateDebug) -> tuple[int, int, int]:
    return (
        0 if candidate.status == "accepted" else 1,
        len(candidate.reasons),
        -int(candidate.scores.get("total_score", 0)),
    )


class RedditLiveAdapter(SourceAdapter):
    source_name = "reddit"
    supports_live = True

    def __init__(self, fetch_json: JSONFetcher | None = None) -> None:
        self.fetch_json = fetch_json or _fetch_json

    async def collect(self, query: str, limit: int) -> list[ComplaintRecord]:
        return (await self.collect_with_debug(query=query, limit=limit)).records

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        if limit < 1:
            raise ValueError("limit must be >= 1")

        requested = max(limit * 12, 20)
        accepted: dict[str, tuple[int, ComplaintRecord]] = {}
        debug_candidates: dict[str, SourceCandidateDebug] = {}
        for search_query in _query_variants(query):
            url = "https://www.reddit.com/search.json?" + urllib.parse.urlencode(
                {
                    "q": search_query,
                    "sort": "relevance",
                    "limit": requested,
                    "type": "link",
                    "raw_json": 1,
                }
            )
            payload = self.fetch_json(url)
            children = payload.get("data", {}).get("children")
            if not isinstance(children, list):
                raise SourceCollectionError(ERROR_CODE_INVALID_PAYLOAD, "reddit response missing children list")

            for child in children:
                data = child.get("data") if isinstance(child, dict) else None
                if not isinstance(data, dict):
                    continue
                title = str(data.get("title", "")).strip()
                body = str(data.get("selftext", "")).strip()
                if not title and not body:
                    continue
                permalink = str(data.get("permalink", "")).strip()
                source_url = f"https://www.reddit.com{permalink}" if permalink else str(data.get("url", "")).strip()
                scores = _candidate_scores(search_query, title, body)
                reasons = _candidate_reasons(scores, topic_min=3, complaint_min=2, total_min=18)
                candidate_id = str(data.get("id", "unknown"))
                debug_candidate = SourceCandidateDebug(
                    source=self.source_name,
                    candidate_id=candidate_id,
                    title=title,
                    body_excerpt=_body_excerpt(body or title),
                    source_url=source_url,
                    status="accepted" if not reasons else "rejected",
                    scores=scores,
                    reasons=reasons,
                    metadata={"subreddit": data.get("subreddit", "unknown"), "search_query": search_query},
                )
                existing_debug = debug_candidates.get(candidate_id)
                if existing_debug is None or _debug_candidate_priority(debug_candidate) < _debug_candidate_priority(existing_debug):
                    debug_candidates[candidate_id] = debug_candidate
                if reasons:
                    continue
                record = ComplaintRecord(
                    id=f"cmp_reddit_live_{candidate_id}",
                    source=self.source_name,
                    source_url=source_url,
                    app_or_topic=query,
                    rating_or_signal=f"score:{int(data.get('score', 0))}",
                    created_at=_iso_from_epoch(float(data.get("created_utc", 0))),
                    title=title,
                    body=body or title,
                    normalized_text=normalize_text(f"{title} {body}"),
                    metadata=_accepted_metadata(
                        self.source_name,
                        {"subreddit": data.get("subreddit", "unknown"), "search_query": search_query},
                        scores,
                    ),
                )
                existing_accepted = accepted.get(candidate_id)
                if existing_accepted is None or scores["total_score"] > existing_accepted[0]:
                    accepted[candidate_id] = (scores["total_score"], record)

        if not accepted:
            raise SourceCollectionError(
                ERROR_CODE_EMPTY_RESULT,
                f"reddit returned no complaint records for '{query}'",
                debug_candidates=list(debug_candidates.values()),
            )

        accepted_items = list(accepted.values())
        accepted_items.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
        return SourceCollectResult(
            records=[record for _, record in accepted_items[:limit]],
            debug_candidates=list(debug_candidates.values()),
        )


class HnAlgoliaLiveAdapter(SourceAdapter):
    source_name = "hn-algolia"
    supports_live = True

    def __init__(self, fetch_json: JSONFetcher | None = None) -> None:
        self.fetch_json = fetch_json or _fetch_json

    async def collect(self, query: str, limit: int) -> list[ComplaintRecord]:
        return (await self.collect_with_debug(query=query, limit=limit)).records

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        if limit < 1:
            raise ValueError("limit must be >= 1")

        requested = max(limit * 12, 20)
        accepted: dict[str, tuple[int, ComplaintRecord]] = {}
        debug_candidates: dict[str, SourceCandidateDebug] = {}
        for search_query in _query_variants(query):
            url = "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
                {
                    "query": search_query,
                    "tags": "comment",
                    "hitsPerPage": requested,
                }
            )
            payload = self.fetch_json(url)
            hits = payload.get("hits")
            if not isinstance(hits, list):
                raise SourceCollectionError(ERROR_CODE_INVALID_PAYLOAD, "hn-algolia response missing hits list")

            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                title = str(hit.get("story_title") or hit.get("title") or query).strip()
                body = _strip_html(str(hit.get("comment_text") or hit.get("story_text") or "")).strip()
                if not body:
                    continue
                story_url = str(hit.get("story_url") or "").strip()
                object_id = str(hit.get("objectID") or "").strip()
                fallback_url = f"https://news.ycombinator.com/item?id={object_id}" if object_id else ""
                source_url = story_url or fallback_url
                scores = _candidate_scores(search_query, title, body)
                title_phrase_match = _has_phrase_like_match(search_query, title)
                body_phrase_match = _has_phrase_like_match(search_query, body)
                reasons = _candidate_reasons(
                    scores,
                    topic_min=2,
                    complaint_min=1,
                    total_min=20,
                    require_phrase_match=False,
                )
                if not title_phrase_match and not body_phrase_match:
                    reasons.append("weak_phrase_match")
                if not title_phrase_match and (scores["complaint_score"] < 3 or scores["product_signal_score"] < 3):
                    reasons.append("weak_contextual_match")
                candidate_key = object_id or source_url or "unknown"
                debug_candidate = SourceCandidateDebug(
                    source=self.source_name,
                    candidate_id=object_id or "unknown",
                    title=title,
                    body_excerpt=_body_excerpt(body),
                    source_url=source_url,
                    status="accepted" if not reasons else "rejected",
                    scores=scores,
                    reasons=reasons,
                    metadata={"author": hit.get("author", "unknown"), "search_query": search_query},
                )
                existing_debug = debug_candidates.get(candidate_key)
                if existing_debug is None or _debug_candidate_priority(debug_candidate) < _debug_candidate_priority(existing_debug):
                    debug_candidates[candidate_key] = debug_candidate
                if reasons:
                    continue
                record = ComplaintRecord(
                    id=f"cmp_hn_algolia_live_{object_id or 'unknown'}",
                    source=self.source_name,
                    source_url=source_url,
                    app_or_topic=title,
                    rating_or_signal=f"points:{int(hit.get('points') or 0)}",
                    created_at=str(hit.get("created_at", "")).strip(),
                    title=title,
                    body=body,
                    normalized_text=normalize_text(f"{title} {body}"),
                    metadata=_accepted_metadata(
                        self.source_name,
                        {"author": hit.get("author", "unknown"), "search_query": search_query},
                        scores,
                    ),
                )
                existing_accepted = accepted.get(candidate_key)
                if existing_accepted is None or scores["total_score"] > existing_accepted[0]:
                    accepted[candidate_key] = (scores["total_score"], record)

        if not accepted:
            raise SourceCollectionError(
                ERROR_CODE_EMPTY_RESULT,
                f"hn-algolia returned no complaint records for '{query}'",
                debug_candidates=list(debug_candidates.values()),
            )

        accepted_items = list(accepted.values())
        accepted_items.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
        return SourceCollectResult(
            records=[record for _, record in accepted_items[:limit]],
            debug_candidates=list(debug_candidates.values()),
        )


class GooglePlayLiveAdapter(SourceAdapter):
    source_name = "google-play"
    supports_live = True

    def __init__(self, fetch_text: TextFetcher | None = None) -> None:
        self.fetch_text = fetch_text or _fetch_text

    async def collect(self, query: str, limit: int) -> list[ComplaintRecord]:
        return (await self.collect_with_debug(query=query, limit=limit)).records

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        if limit < 1:
            raise ValueError("limit must be >= 1")

        search_url = "https://play.google.com/store/search?" + urllib.parse.urlencode(
            {"c": "apps", "q": query, "hl": "en_US", "gl": "US"}
        )
        search_html = self.fetch_text(search_url)
        app_ids = list(dict.fromkeys(_PLAY_APP_ID_RE.findall(search_html)))
        if not app_ids:
            raise SourceCollectionError(
                ERROR_CODE_EMPTY_RESULT,
                f"google-play search returned no app candidates for '{query}'",
            )

        app_id = app_ids[0]
        review_url = "https://play.google.com/store/ereview?" + urllib.parse.urlencode(
            {"id": app_id, "hl": "en_US", "gl": "US"}
        )
        review_html = self.fetch_text(review_url)
        lowered = review_html.lower()
        debug_candidates = [
            SourceCandidateDebug(
                source=self.source_name,
                candidate_id=app_id,
                title=app_id,
                body_excerpt="google-play candidate discovered from public search",
                source_url=review_url,
                status="rejected",
                scores={"topic_score": 1, "complaint_score": 0, "product_signal_score": 1, "promo_penalty": 0, "total_score": 6},
                reasons=["review_page_requires_login"],
                metadata={"search_candidate": True},
            )
        ]
        if "accounts.google.com" in lowered or "signin" in lowered:
            raise SourceCollectionError(
                ERROR_CODE_SOURCE_UNAVAILABLE,
                f"google-play review content for {app_id} currently requires sign-in",
                debug_candidates=debug_candidates,
            )

        raise SourceCollectionError(
            ERROR_CODE_INVALID_PAYLOAD,
            f"google-play live review parsing is not yet stable for {app_id}",
            debug_candidates=debug_candidates,
        )


def build_live_adapters() -> dict[str, SourceAdapter]:
    return {
        "google-play": GooglePlayLiveAdapter(),
        "reddit": RedditLiveAdapter(),
        "hn-algolia": HnAlgoliaLiveAdapter(),
    }
