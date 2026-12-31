from __future__ import annotations

import logging
import math
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.db.service import BaseService
from app.modules.logs.repository import Repository
from app.modules.logs.schemas import TelemetryBatchRequest, TelemetryEventRequest


ALLOWED_EVENT_NAMES = {
    "app.start",
    "page.view",
    "nav.click",
    "auth.login_open",
    "auth.login_success",
    "auth.login_failure",
    "auth.logout",
    "account.competitive_change",
    "account.password_change_success",
    "account.password_change_failure",
    "home.contact_submit",
    "home.contact_mailto_opened",
    "stats.private_view",
    "stats.season_change",
    "stats.profile_view",
    "stats.profile_loaded",
    "stats.game_detail_open",
    "stats.game_detail_loaded",
    "stats.game_detail_close",
    "stats.contribution_sort",
    "stats.global_section_view",
    "record.open",
    "record.start",
    "record.player_select",
    "record.action",
    "record.swap",
    "record.pause",
    "record.resume",
    "record.undo",
    "record.cancel",
    "record.draft_resume",
    "record.draft_discard",
    "record.save_attempt",
    "record.save_success",
    "record.save_failure",
    "record.balance_attempt",
    "record.balance_success",
    "record.balance_failure",
    "record.setup_slot_select",
    "record.setup_player_assign",
    "record.setup_swap_roles",
    "record.setup_switch_teams",
    "record.setup_swap_sides",
    "settings.section_view",
    "settings.view",
    "admin.view",
    "admin.player_create",
    "admin.season_create",
    "admin.season_reschedule",
    "admin.role_update",
    "admin.password_reset",
    "admin.game_delete",
    "ui.error",
    "audit.login_success",
    "audit.login_failure",
    "audit.initial_setup_complete",
    "audit.private_dashboard_access",
    "audit.ranking_access",
    "audit.duos_access",
    "audit.games_list_access",
    "audit.player_profile_access",
    "audit.game_detail_access",
    "custom.event",
}

SENSITIVE_KEY_PARTS = (
    "password",
    "passwd",
    "pwd",
    "token",
    "secret",
    "credential",
    "authorization",
    "cookie",
    "email",
    "username",
    "name",
)
MAX_STRING_LENGTH = 240
MAX_PROPERTY_KEYS = 30
MAX_ARRAY_ITEMS = 16
MAX_NESTING_DEPTH = 3
logger = logging.getLogger(__name__)


class Service(BaseService[Repository]):
    def __init__(
        self,
        db_pool: ThreadedConnectionPool | None = None,
        *,
        conn: connection | None = None,
    ) -> None:
        self.repository = Repository(db_pool, conn=conn)

    def log_telemetry_batch(
        self,
        batch: TelemetryBatchRequest,
        *,
        user: dict[str, Any] | None,
        request: Request,
    ) -> int:
        client = batch.client
        player_id = _safe_player_id(user)
        rows = []

        for event in batch.events:
            event_name = event.name if event.name in ALLOWED_EVENT_NAMES else "custom.event"
            route = event.route or (client.route if client else None)
            properties = _sanitize_properties(event.properties)
            session_id = event.session_id or (client.session_id if client else None)
            page_view_id = event.page_view_id or (client.page_view_id if client else None)
            if session_id:
                properties.setdefault("session_id", _bounded(session_id, 96))
            if page_view_id:
                properties.setdefault("page_view_id", _bounded(page_view_id, 96))
            if event.page:
                properties.setdefault("page", _bounded(event.page, 180))
            rows.append(
                {
                    "time": _safe_datetime(event.occurred_at),
                    "event_name": event_name,
                    "route": _bounded(route or request.url.path, 160),
                    "player_id": player_id,
                    "properties": properties,
                }
            )

        try:
            return self.repository.log_telemetry_events(rows)
        except Exception:
            self.repository.rollback()
            raise


def log_server_event(
    *,
    db_pool: ThreadedConnectionPool,
    request: Request,
    user: dict[str, Any] | None,
    name: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """Keep telemetry failures from blocking a login or private data request."""
    try:
        event = TelemetryEventRequest(name=name, route=request.url.path, properties=properties or {})
        with Service(db_pool) as logs:
            logs.log_telemetry_batch(
                TelemetryBatchRequest(events=[event]),
                user=user,
                request=request,
            )
    except Exception:
        logger.exception("Failed to record server telemetry event %s", name)


def _safe_player_id(user: dict[str, Any] | None) -> int | None:
    try:
        return int(user["id"]) if user and user.get("id") is not None else None
    except (TypeError, ValueError):
        return None


def _safe_datetime(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _bounded(value: Any, max_length: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:max_length]


def _sanitize_key(key: Any) -> str:
    text = str(key).strip().lower().replace(" ", "_")
    clean = "".join(char for char in text if char.isalnum() or char in "._-")
    return (clean or "property")[:80]


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def _sanitize_value(value: Any, depth: int) -> Any:
    if depth > MAX_NESTING_DEPTH:
        return _bounded(value, 120)

    if value is None or isinstance(value, bool):
        return value

    if isinstance(value, int):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, str):
        return value.strip()[:MAX_STRING_LENGTH]

    if isinstance(value, (list, tuple, set)):
        return [_sanitize_value(item, depth + 1) for item in list(value)[:MAX_ARRAY_ITEMS]]

    if isinstance(value, dict):
        output: dict[str, Any] = {}
        for raw_key, raw_value in list(value.items())[:MAX_PROPERTY_KEYS]:
            key = _sanitize_key(raw_key)
            output[key] = "[redacted]" if _is_sensitive_key(key) else _sanitize_value(raw_value, depth + 1)
        return output

    return _bounded(value, MAX_STRING_LENGTH)


def _sanitize_properties(properties: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(properties, dict):
        return {}
    return _sanitize_value(properties, 0)
