from datetime import datetime, timedelta, timezone

from access_control import (
    DEFAULT_LOCK_MESSAGE,
    DEFAULT_POLL_SECONDS,
    AccessGate,
    AccessStatus,
    AppControlState,
    clamp_poll_seconds,
    normalize_message,
    parse_control_document,
)


def test_parse_locked_document():
    state = parse_control_document({
        "fields": {
            "locked": {"booleanValue": True},
            "message": {"stringValue": "Scheduled maintenance"},
            "pollSeconds": {"integerValue": "10"},
            "updatedAt": {"timestampValue": "2026-12-14T02:24:19Z"},
            "updatedBy": {"stringValue": "admin@lumeed.test"},
        }
    })

    assert state.locked is True
    assert state.message == "Scheduled maintenance"
    assert state.poll_seconds == 10
    assert state.updated_at == "2026-12-14T02:24:19Z"
    assert state.updated_by == "admin@lumeed.test"


def test_parse_unlocked_document_with_missing_optional_fields():
    state = parse_control_document({"fields": {"locked": {"booleanValue": False}}})

    assert state.locked is False
    assert state.message == ""
    assert state.poll_seconds is None
    assert state.updated_at is None


def test_parse_empty_payload_is_unlocked():
    state = parse_control_document({})

    assert state.locked is False
    assert state.message == ""


def test_clamp_poll_seconds():
    assert clamp_poll_seconds(None) == DEFAULT_POLL_SECONDS
    assert clamp_poll_seconds(5) == 10
    assert clamp_poll_seconds(600) == 300
    assert clamp_poll_seconds("30") == 30


def test_message_normalization():
    assert normalize_message(None) == DEFAULT_LOCK_MESSAGE
    assert normalize_message("  ") == DEFAULT_LOCK_MESSAGE
    assert normalize_message('""') == DEFAULT_LOCK_MESSAGE
    assert normalize_message(" Custom ") == "Custom"


def test_initial_failure_blocks_immediately():
    gate = AccessGate()

    changed = gate.apply_failure("offline")

    assert changed is True
    assert gate.status == AccessStatus.UNVERIFIED
    assert gate.is_blocked is True


def test_failures_within_grace_do_not_lock_an_unlocked_session():
    gate = AccessGate()
    gate.apply_success(AppControlState(locked=False))
    start = datetime(2026, 12, 14, tzinfo=timezone.utc)

    gate.apply_failure("blip", start)
    gate.apply_failure("blip", start + timedelta(minutes=4))

    assert gate.status == AccessStatus.UNLOCKED
    assert gate.consecutive_failures == 2


def test_failures_past_grace_block_the_app():
    gate = AccessGate()
    gate.apply_success(AppControlState(locked=False))
    start = datetime(2026, 12, 14, tzinfo=timezone.utc)

    gate.apply_failure("blip", start)
    gate.apply_failure("blip", start + timedelta(minutes=4))
    changed = gate.apply_failure("offline", start + timedelta(minutes=5))

    assert changed is True
    assert gate.status == AccessStatus.UNVERIFIED
    assert gate.is_blocked is True


def test_locked_response_blocks_with_remote_message():
    gate = AccessGate()
    gate.apply_success(AppControlState(locked=False))

    changed = gate.apply_success(
        AppControlState(locked=True, message="Locked for maintenance")
    )

    assert changed is True
    assert gate.status == AccessStatus.LOCKED
    assert gate.message == "Locked for maintenance"


def test_failure_never_downgrades_a_confirmed_lock():
    gate = AccessGate()
    gate.apply_success(AppControlState(locked=True, message="Locked"))

    changed = gate.apply_failure("offline")

    assert changed is False
    assert gate.status == AccessStatus.LOCKED
    assert gate.message == "Locked"


def test_success_recovers_from_locked_or_unverified():
    gate = AccessGate()
    gate.apply_success(AppControlState(locked=True, message="Locked"))

    changed = gate.apply_success(AppControlState(locked=False))

    assert changed is True
    assert gate.status == AccessStatus.UNLOCKED
    assert gate.message == ""
    assert gate.consecutive_failures == 0
