"""Shared inactive-player redaction helpers."""

from __future__ import annotations

from typing import Any


REDACTED_PLAYER_NAME = "REDACTED"


def display_username(
    row: dict[str, Any],
    username_key: str = "username",
    active_key: str = "is_active",
) -> str:
    return str(row.get(username_key) or "") if bool(row.get(active_key, True)) else REDACTED_PLAYER_NAME
