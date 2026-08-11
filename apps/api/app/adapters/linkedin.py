"""LinkedIn company data adapter using one or more Apify actors.

The adapter uses a shared throttle, then runs a configurable set of Apify
actors against the same LinkedIn company URL:

- company profile actor: firmographics, description, HQ, followers, size
- posts actor: recent posts and engagement signals
- employees actor: employee / people enrichment

Results are merged before the normalize layer and then converted into a
SourceResult. Credentials are never logged or stored in evidence.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.adapters.protocols import (
    FailureCode,
    SourceRequest,
    SourceResult,
    failed_result,
    succeeded_result,
)
from app.companies.identity import normalize_linkedin_url
from app.enrichment.normalize import normalize_crawl_payload
from app.infrastructure.linkedin_throttle import LinkedInThrottleCoordinator
from app.infrastructure.settings import Settings
from app.models.enums import SourceType

logger = logging.getLogger("company_enrichment.adapters.linkedin")

_SOURCE_TYPE = SourceType.LINKEDIN
_APIFY_BASE_URL = "https://api.apify.com/v2"
_TERMINAL_RUN_STATUSES = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}


@dataclass(frozen=True)
class LinkedInActorConfig:
    name: str
    actor_id: str
    kind: str
    enabled: bool = True


class ApifyLinkedInAdapter:
    """LinkedIn adapter that can query multiple Apify actors for one company."""

    def __init__(
        self,
        throttle: LinkedInThrottleCoordinator,
        settings: Settings,
    ) -> None:
        self._throttle = throttle
        self._settings = settings
        self._max_retries = settings.linkedin_max_retries
        self._poll_interval = settings.apify_poll_interval_seconds
        self._poll_timeout = settings.apify_poll_timeout_seconds
        self._actors = self._build_actor_configs(settings)

    async def collect(self, request: SourceRequest) -> SourceResult:
        now = datetime.now(tz=UTC)

        try:
            normalized = normalize_linkedin_url(request.target)
        except Exception:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_INVALID_INPUT,
                failure_detail="Target is not a valid LinkedIn company URL.",
                observed_at=now,
            )

        if not self._settings.apify_api_token:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_AUTH_REQUIRED,
                failure_detail="Apify API token is not configured.",
                observed_at=now,
            )

        last_failure_code = FailureCode.SOURCE_UNAVAILABLE
        last_failure_detail = "No attempts made."

        for attempt_num in range(1, self._max_retries + 2):
            now = datetime.now(tz=UTC)
            remaining = (request.deadline - now).total_seconds()
            if remaining <= 0:
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_TIMEOUT,
                    failure_detail="Deadline exceeded before acquiring throttle.",
                    observed_at=now,
                )

            lease_id, wait_seconds = await self._acquire_lease(request.attempt_id)
            if lease_id is None:
                remaining = (request.deadline - datetime.now(tz=UTC)).total_seconds()
                if remaining <= 0:
                    return failed_result(
                        _SOURCE_TYPE,
                        failure_code=FailureCode.SOURCE_TIMEOUT,
                        failure_detail="Deadline exceeded before acquiring throttle.",
                        observed_at=datetime.now(tz=UTC),
                    )
                if wait_seconds is not None and wait_seconds > remaining:
                    return failed_result(
                        _SOURCE_TYPE,
                        failure_code=FailureCode.SOURCE_TIMEOUT,
                        failure_detail="Deadline would expire before throttle becomes available.",
                        observed_at=datetime.now(tz=UTC),
                    )
                await asyncio.sleep(min(wait_seconds or 1.0, max(0.1, remaining)))
                continue

            try:
                result = await self._run_all_actors(
                    request=request,
                    normalized_url=normalized,
                    lease_id=lease_id,
                )
            finally:
                await self._release_lease(request.attempt_id)

            if result.outcome == "SUCCEEDED":
                return result

            last_failure_code = result.failure_code or FailureCode.SOURCE_UNAVAILABLE
            last_failure_detail = result.failure_detail or "LinkedIn collection failed."

            if last_failure_code in {
                FailureCode.SOURCE_AUTH_REQUIRED,
                FailureCode.SOURCE_BLOCKED,
                FailureCode.SOURCE_INVALID_INPUT,
                FailureCode.SOURCE_UNSAFE_TARGET,
            }:
                return result

            if last_failure_code == FailureCode.SOURCE_RATE_LIMITED and result.retry_after_seconds:
                await asyncio.sleep(result.retry_after_seconds)

            if attempt_num > self._max_retries:
                break

        return failed_result(
            _SOURCE_TYPE,
            failure_code=last_failure_code,
            failure_detail=f"Max retries ({self._max_retries}) exhausted. {last_failure_detail}",
            observed_at=datetime.now(tz=UTC),
        )

    async def _run_all_actors(
        self,
        *,
        request: SourceRequest,
        normalized_url: str,
        lease_id: uuid.UUID,
    ) -> SourceResult:
        headers = {
            "Authorization": f"Bearer {self._settings.apify_api_token}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=self._poll_timeout) as client:
            results: list[dict[str, Any]] = []
            evidence: dict[str, Any] = {"source_url": request.target, "actors": []}
            failures: list[dict[str, Any]] = []

            for actor in self._actors:
                if not actor.enabled:
                    continue
                logger.info(
                    "linkedin_actor_start",
                    extra={
                        "attempt_id": str(request.attempt_id),
                        "lease_id": str(lease_id),
                        "actor": actor.name,
                        "kind": actor.kind,
                    },
                )
                actor_result = await self._run_actor(
                    client=client,
                    headers=headers,
                    actor=actor,
                    request=request,
                    target_url=normalized_url,
                    lease_id=lease_id,
                )
                if isinstance(actor_result, SourceResult):
                    if actor_result.outcome == "FAILED":
                        failures.append(
                            {
                                "actor": actor.name,
                                "failure_code": actor_result.failure_code.value
                                if actor_result.failure_code
                                else None,
                                "failure_detail": actor_result.failure_detail,
                            }
                        )
                        if actor_result.failure_code in {
                            FailureCode.SOURCE_AUTH_REQUIRED,
                            FailureCode.SOURCE_BLOCKED,
                            FailureCode.SOURCE_INVALID_INPUT,
                            FailureCode.SOURCE_UNSAFE_TARGET,
                        }:
                            return actor_result
                        continue
                    logger.info(
                        "linkedin_actor_skipped",
                        extra={"attempt_id": str(request.attempt_id), "actor": actor.name},
                    )
                    continue

                actor_payload, actor_evidence = actor_result
                results.append(actor_payload)
                evidence["actors"].append({"name": actor.name, **actor_evidence})
                logger.info(
                    "linkedin_actor_succeeded",
                    extra={
                        "attempt_id": str(request.attempt_id),
                        "actor": actor.name,
                        "kind": actor.kind,
                    },
                )

            merged = _merge_actor_payloads(results)
            merged = normalize_crawl_payload(merged, source_type=_SOURCE_TYPE)

            if not any(merged.get(k) for k in ("name", "description", "industry", "employee_count")):
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_NO_DATA,
                    failure_detail=f"LinkedIn actors returned no useful company data. Failures: {failures}",
                    observed_at=datetime.now(tz=UTC),
                )

            return succeeded_result(
                _SOURCE_TYPE,
                candidate_fields=merged,
                evidence=evidence,
                observed_at=datetime.now(tz=UTC),
            )

    async def _run_actor(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        actor: LinkedInActorConfig,
        request: SourceRequest,
        target_url: str,
        lease_id: uuid.UUID,
    ) -> tuple[dict[str, Any], dict[str, Any]] | SourceResult:
        run_result = await self._create_run(client, headers, actor.actor_id, target_url)
        if isinstance(run_result, SourceResult):
            return run_result

        run_id: str = run_result
        logger.info(
            "linkedin_apify_run_created",
            extra={
                "attempt_id": str(request.attempt_id),
                "lease_id": str(lease_id),
                "run_id": run_id,
                "actor": actor.name,
            },
        )

        poll_result = await self._poll_run(client, headers, run_id=run_id, request=request)
        if isinstance(poll_result, SourceResult):
            return poll_result

        if poll_result != "SUCCEEDED":
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNAVAILABLE,
                failure_detail=f"{actor.name} ended with status '{poll_result}'.",
                observed_at=datetime.now(tz=UTC),
            )

        return await self._fetch_dataset(client, headers, run_id=run_id, request=request, actor=actor)

    async def _create_run(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        actor_id: str,
        target_url: str,
    ) -> str | SourceResult:
        url = f"{_APIFY_BASE_URL}/acts/{actor_id}/runs"
        body = {"startUrls": [{"url": target_url}], "companies": [target_url], "maxItems": 1}
        try:
            response = await client.post(url, headers=headers, json=body)
        except httpx.TimeoutException:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_TIMEOUT,
                failure_detail="Timeout while creating Apify run.",
                observed_at=datetime.now(tz=UTC),
            )
        except httpx.ConnectError as exc:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNAVAILABLE,
                failure_detail=f"Connection error creating Apify run: {type(exc).__name__}",
                observed_at=datetime.now(tz=UTC),
            )

        if response.status_code in {401, 403}:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_AUTH_REQUIRED,
                failure_detail="Apify API token rejected.",
                observed_at=datetime.now(tz=UTC),
            )
        if response.status_code == 429:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_RATE_LIMITED,
                failure_detail="Apify returned HTTP 429 when creating run.",
                observed_at=datetime.now(tz=UTC),
                retry_after_seconds=_parse_retry_after(response),
            )
        if response.status_code >= 500:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_UNAVAILABLE,
                failure_detail=f"Apify returned HTTP {response.status_code} when creating run.",
                observed_at=datetime.now(tz=UTC),
            )

        try:
            data = response.json()
            return str(data["data"]["id"])
        except Exception:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_PARSE_FAILED,
                failure_detail="Could not parse Apify run creation response.",
                observed_at=datetime.now(tz=UTC),
            )

    async def _poll_run(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        *,
        run_id: str,
        request: SourceRequest,
    ) -> str | SourceResult:
        poll_url = f"{_APIFY_BASE_URL}/actor-runs/{run_id}"
        abort_url = f"{_APIFY_BASE_URL}/actor-runs/{run_id}/abort"

        while True:
            now = datetime.now(tz=UTC)
            remaining = (request.deadline - now).total_seconds()
            if remaining <= 0:
                try:
                    await client.post(abort_url, headers=headers)
                except Exception:
                    logger.warning("linkedin_apify_abort_failed", extra={"run_id": run_id})
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_TIMEOUT,
                    failure_detail="Deadline exceeded while polling Apify run.",
                    observed_at=now,
                )

            try:
                response = await client.get(poll_url, headers=headers)
                response.raise_for_status()
                status = response.json()["data"]["status"]
            except httpx.TimeoutException:
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_TIMEOUT,
                    failure_detail="Timeout while polling Apify run status.",
                    observed_at=datetime.now(tz=UTC),
                )
            except Exception as exc:
                return failed_result(
                    _SOURCE_TYPE,
                    failure_code=FailureCode.SOURCE_UNAVAILABLE,
                    failure_detail=f"Error polling Apify run: {type(exc).__name__}",
                    observed_at=datetime.now(tz=UTC),
                )

            if status in _TERMINAL_RUN_STATUSES:
                return status

            await asyncio.sleep(self._poll_interval)

    async def _fetch_dataset(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        *,
        run_id: str,
        request: SourceRequest,
        actor: LinkedInActorConfig,
    ) -> tuple[dict[str, Any], dict[str, Any]] | SourceResult:
        dataset_url = f"{_APIFY_BASE_URL}/actor-runs/{run_id}/dataset/items"
        try:
            response = await client.get(dataset_url, headers=headers, params={"limit": 50})
            response.raise_for_status()
            items: list[dict[str, Any]] = response.json()
        except Exception as exc:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_PARSE_FAILED,
                failure_detail=f"Failed to fetch Apify dataset: {type(exc).__name__}",
                observed_at=datetime.now(tz=UTC),
            )

        if not items:
            return failed_result(
                _SOURCE_TYPE,
                failure_code=FailureCode.SOURCE_NO_DATA,
                failure_detail=f"{actor.name} returned no records.",
                observed_at=datetime.now(tz=UTC),
            )

        mapped = _map_actor_output(items, actor=actor, target_url=request.target)
        return mapped

    async def _acquire_lease(self, attempt_id: uuid.UUID) -> tuple[uuid.UUID | None, float | None]:
        from app.infrastructure.db import SessionFactory

        async with SessionFactory() as session:
            async with session.begin():
                result = await self._throttle.acquire(session, attempt_id=attempt_id)
        if result.acquired:
            return result.lease_id, None
        return None, result.wait_seconds

    async def _release_lease(self, attempt_id: uuid.UUID) -> None:
        from app.infrastructure.db import SessionFactory

        try:
            async with SessionFactory() as session:
                async with session.begin():
                    await self._throttle.release(session, attempt_id=attempt_id)
        except Exception:
            logger.exception("linkedin_throttle_release_error", extra={"attempt_id": str(attempt_id)})

    @staticmethod
    def _build_actor_configs(settings: Settings) -> list[LinkedInActorConfig]:
        actors = [
            LinkedInActorConfig(
                name="company_profile",
                actor_id=settings.apify_actor_id,
                kind="company_profile",
                enabled=bool(settings.apify_actor_id),
            ),
            LinkedInActorConfig(
                name="company_posts",
                actor_id=settings.apify_posts_actor_id,
                kind="posts",
                enabled=bool(settings.apify_posts_actor_id),
            ),
            LinkedInActorConfig(
                name="company_employees",
                actor_id=settings.apify_employees_actor_id,
                kind="employees",
                enabled=bool(settings.apify_employees_actor_id),
            ),
        ]
        return [actor for actor in actors if actor.enabled]


def _map_actor_output(
    items: list[dict[str, Any]], *, actor: LinkedInActorConfig, target_url: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    if actor.kind == "posts":
        return _map_posts_output(items, target_url=target_url)
    if actor.kind == "employees":
        return _map_employees_output(items, target_url=target_url)
    return _map_company_output(items[0], target_url=target_url)


def _map_company_output(item: dict[str, Any], *, target_url: str) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_linkedin = item.get("linkedinUrl") or item.get("url") or target_url
    try:
        linkedin_url = normalize_linkedin_url(raw_linkedin) or target_url
    except Exception:
        linkedin_url = target_url

    candidate_fields: dict[str, Any] = {
        "name": _str(item.get("name") or item.get("companyName")),
        "linkedin": linkedin_url,
        "description": _str(item.get("description") or item.get("about")),
        "industry": _extract_first(item.get("industries") or item.get("industry")),
        "employee_count": _int(item.get("employeeCount") or item.get("staffCount")),
        "founded_year": _int(
            item.get("foundedOn", {}).get("year")
            if isinstance(item.get("foundedOn"), dict)
            else item.get("foundedYear")
        ),
        "website": _str(item.get("companyPageUrl") or item.get("website")),
        "city": _extract_location(item, "city"),
        "country": _extract_location(item, "country"),
        "additionalFields": {
            "linkedinFollowers": _int(item.get("followerCount")),
            "hq": item.get("headquarters"),
            "companyType": _str(item.get("companyType")),
            "specialities": _normalize_string_list(item.get("specialities")),
            "similarCompanies": item.get("similarCompanies"),
        },
    }

    evidence = {
        "source_url": target_url,
        "follower_count": _int(item.get("followerCount")),
        "headquarters": item.get("headquarters"),
        "company_type": _str(item.get("companyType")),
        "specialities": _normalize_string_list(item.get("specialities")),
    }
    return candidate_fields, evidence


def _map_posts_output(items: list[dict[str, Any]], *, target_url: str) -> tuple[dict[str, Any], dict[str, Any]]:
    posts = []
    signals = []
    for item in items:
        content = _str(item.get("content") or item.get("text"))
        if not content:
            continue
        posts.append(
            {
                "content": content,
                "postedAt": item.get("postedAt") or item.get("timestamp"),
                "reactionCount": item.get("reactionCount"),
                "commentCount": item.get("commentCount"),
                "repostCount": item.get("repostCount"),
                "mediaType": item.get("mediaType"),
                "articleTitle": item.get("article_title"),
                "articleUrl": item.get("article_url"),
            }
        )
        signals.append(
            {
                "type": "LINKEDIN_POST",
                "content": content,
                "observed_at": item.get("postedAt") or item.get("timestamp"),
            }
        )

    return (
        {
            "people": [],
            "signals": signals,
            "additionalFields": {"recentPosts": posts},
        },
        {"source_url": target_url, "post_count": len(posts)},
    )


def _map_employees_output(items: list[dict[str, Any]], *, target_url: str) -> tuple[dict[str, Any], dict[str, Any]]:
    people = []
    for item in items:
        name = _str(item.get("name") or item.get("fullName"))
        if not name:
            continue
        people.append(
            {
                "name": name,
                "title": _str(item.get("jobTitle") or item.get("title")),
                "linkedinUrl": _str(item.get("linkedinUrl") or item.get("profileUrl")),
                "predictedEmail": _str(item.get("email")),
                "decisionMakingRole": _str(item.get("decisionMakingRole")),
            }
        )
    return (
        {"people": people, "additionalFields": {"employeeProfiles": people}},
        {"source_url": target_url, "employee_count": len(people)},
    )


def _extract_first(value: Any) -> str | None:
    if isinstance(value, list):
        for item in value:
            text = _str(item)
            if text:
                return text
        return None
    return _str(value)


def _extract_location(item: dict[str, Any], key: str) -> str | None:
    locations = item.get("locations") or item.get("headquarters")
    if isinstance(locations, dict):
        return _str(locations.get(key))
    if isinstance(locations, list) and locations:
        first = locations[0]
        if isinstance(first, dict):
            return _str(first.get(key))
    return None


def _normalize_string_list(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, list):
        cleaned = [_str(item) for item in value]
        return [item for item in cleaned if item]
    return None


def _merge_actor_payloads(payloads: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    additional_fields: dict[str, Any] = {}
    people: list[dict[str, Any]] = []
    signals: list[dict[str, Any]] = []

    for payload in payloads:
        for key, value in payload.items():
            if key == "additionalFields" and isinstance(value, dict):
                additional_fields.update(value)
            elif key == "people" and isinstance(value, list):
                people.extend(value)
            elif key == "signals" and isinstance(value, list):
                signals.extend(value)
            elif value is not None and merged.get(key) is None:
                merged[key] = value

    if people:
        merged["people"] = people
    if signals:
        merged["signals"] = signals
    merged["additionalFields"] = additional_fields or {}
    return merged


def _str(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None
