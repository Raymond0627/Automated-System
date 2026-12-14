"""Remote access control for Lumeed QScan.

The Lumeed Control admin page writes a Firestore document:

    lumeed_app_control/qscan
    {
      locked:      false,
      message:     "Shown while locked",
      pollSeconds: 15,
      updatedAt:   "...",
      updatedBy:   "..."
    }

This module contains the pure state machine and document parsing so they can be
tested without Qt. The Qt network/polling wrapper lives in
``ui/access_service.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Optional


PROJECT_ID = "control-app-a4535"
# Firebase Web API keys are public client identifiers, not secrets. Firestore
# rules allow public reads and deny every unauthenticated write; only signed-in
# portal admins can change control documents.
API_KEY = "AIzaSyCvhyPgif3Kp7FVr4p4hAN9P673oTHeAnE"
COLLECTION = "lumeed_app_control"
APP_ID = "qscan"

DEFAULT_POLL_SECONDS = 15
MIN_POLL_SECONDS = 10
MAX_POLL_SECONDS = 300
BLOCKED_RETRY_SECONDS = 10
FAILURE_GRACE = timedelta(minutes=5)

DEFAULT_LOCK_MESSAGE = (
    "This application has been temporarily locked by Lumeed IT. "
    "Please contact the IT department for assistance."
)
VERIFICATION_MESSAGE = (
    "Lumeed QScan could not verify its access status. "
    "Connect to the internet and try again."
)


class AccessStatus(str, Enum):
    VERIFYING = "verifying"
    UNLOCKED = "unlocked"
    LOCKED = "locked"
    UNVERIFIED = "unverified"


@dataclass(frozen=True)
class AppControlState:
    locked: bool = False
    message: str = ""
    poll_seconds: Optional[int] = None
    updated_at: Optional[str] = None
    updated_by: str = ""


def build_document_url(app_id: str = APP_ID) -> str:
    return (
        "https://firestore.googleapis.com/v1/projects/"
        f"{PROJECT_ID}/databases/(default)/documents/{COLLECTION}/{app_id}"
        f"?key={API_KEY}"
    )


def clamp_poll_seconds(value: Optional[int]) -> int:
    try:
        seconds = int(value) if value is not None else DEFAULT_POLL_SECONDS
    except (TypeError, ValueError):
        seconds = DEFAULT_POLL_SECONDS
    return max(MIN_POLL_SECONDS, min(MAX_POLL_SECONDS, seconds))


def normalize_message(message: Optional[str]) -> str:
    text = (message or "").strip()
    if not text or text == '""':
        return DEFAULT_LOCK_MESSAGE
    return text


def _read_string(fields: dict[str, Any], name: str) -> str:
    value = fields.get(name)
    if not isinstance(value, dict):
        return ""
    text = value.get("stringValue")
    return text if isinstance(text, str) else ""


def _read_int(fields: dict[str, Any], name: str) -> Optional[int]:
    value = fields.get(name)
    if not isinstance(value, dict):
        return None
    raw = value.get("integerValue")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _read_timestamp(fields: dict[str, Any], name: str) -> Optional[str]:
    value = fields.get(name)
    if not isinstance(value, dict):
        return None
    text = value.get("timestampValue")
    return text if isinstance(text, str) else None


def parse_control_document(payload: dict[str, Any]) -> AppControlState:
    fields = payload.get("fields") if isinstance(payload, dict) else None
    if not isinstance(fields, dict):
        fields = {}

    locked_value = fields.get("locked")
    locked = bool(
        locked_value.get("booleanValue", False)
        if isinstance(locked_value, dict)
        else False
    )

    return AppControlState(
        locked=locked,
        message=_read_string(fields, "message"),
        poll_seconds=_read_int(fields, "pollSeconds"),
        updated_at=_read_timestamp(fields, "updatedAt"),
        updated_by=_read_string(fields, "updatedBy"),
    )


class AccessGate:
    """Strict launch verification with a short running-session grace period."""

    def __init__(self) -> None:
        self.status = AccessStatus.VERIFYING
        self.message = ""
        self.consecutive_failures = 0
        self._first_failure_at: Optional[datetime] = None

    @property
    def is_blocked(self) -> bool:
        return self.status != AccessStatus.UNLOCKED

    def apply_success(
        self,
        state: AppControlState,
        now: Optional[datetime] = None,
    ) -> bool:
        previous = self.status
        self.consecutive_failures = 0
        self._first_failure_at = None

        if state.locked:
            self.status = AccessStatus.LOCKED
            self.message = normalize_message(state.message)
        else:
            self.status = AccessStatus.UNLOCKED
            self.message = ""

        return previous != self.status

    def apply_failure(
        self,
        error: Optional[str],
        now: Optional[datetime] = None,
    ) -> bool:
        previous = self.status

        # A server-confirmed lock is stronger than a connectivity failure.
        if self.status == AccessStatus.LOCKED:
            return False

        current = now or datetime.now(timezone.utc)
        if self._first_failure_at is None:
            self._first_failure_at = current
        self.consecutive_failures += 1

        if (
            self.status == AccessStatus.UNLOCKED
            and current - self._first_failure_at < FAILURE_GRACE
        ):
            return False

        self.status = AccessStatus.UNVERIFIED
        self.message = VERIFICATION_MESSAGE
        return previous != self.status
