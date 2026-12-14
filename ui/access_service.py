"""Qt wrapper around the remote access-control document.

Uses QtNetwork so the Firestore lookup never blocks the GUI. The pure state
machine and JSON parsing live in ``access_control.py``.
"""

from __future__ import annotations

import json
import time
from datetime import datetime

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from access_control import (
    AccessGate,
    AccessStatus,
    AppControlState,
    BLOCKED_RETRY_SECONDS,
    DEFAULT_POLL_SECONDS,
    build_document_url,
    clamp_poll_seconds,
    parse_control_document,
)
from paths import DATA_DIR


class AccessControlService(QObject):
    """Polls the Lumeed Control document and emits the current access state."""

    status_changed = pyqtSignal(object, str, str)  # (AccessStatus, message, error)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._gate = AccessGate()
        self._manager = QNetworkAccessManager(self)
        self._manager.finished.connect(self._on_finished)

        self._poll_timer = QTimer(self)
        self._poll_timer.setSingleShot(True)
        self._poll_timer.timeout.connect(self._start_request)

        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.timeout.connect(self._on_timeout)

        self._reply = None
        self._started = False
        self._in_flight = False
        self._manual_pending = False
        self._timeout_hit = False
        self._poll_seconds = DEFAULT_POLL_SECONDS
        self._last_error = ""
        self._last_log_at = 0.0

    @property
    def status(self) -> AccessStatus:
        return self._gate.status

    @property
    def message(self) -> str:
        return self._gate.message

    @property
    def is_blocked(self) -> bool:
        return self._gate.is_blocked

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._start_request()

    def stop(self) -> None:
        self._started = False
        self._poll_timer.stop()
        self._timeout_timer.stop()
        if self._reply is not None:
            try:
                self._reply.abort()
            except Exception:
                pass
            self._reply = None
        self._in_flight = False
        self._manual_pending = False

    def check_now(self) -> None:
        if not self._started:
            return
        if self._in_flight:
            self._manual_pending = True
            return
        self._poll_timer.stop()
        self._start_request()

    def _start_request(self) -> None:
        if not self._started or self._in_flight:
            return

        self._in_flight = True
        self._timeout_hit = False

        request = QNetworkRequest(QUrl(build_document_url()))
        request.setRawHeader(b"Accept", b"application/json")
        request.setHeader(
            QNetworkRequest.KnownHeaders.UserAgentHeader,
            "LumeedQScan-Access/1.0",
        )

        self._reply = self._manager.get(request)
        self._timeout_timer.start(10000)

    def _on_timeout(self) -> None:
        if self._in_flight and self._reply is not None:
            self._timeout_hit = True
            self._reply.abort()

    def _on_finished(self, reply) -> None:
        if reply is not self._reply:
            reply.deleteLater()
            return

        self._timeout_timer.stop()
        self._in_flight = False
        self._reply = None

        if not self._started:
            reply.deleteLater()
            return

        status_code = reply.attribute(
            QNetworkRequest.Attribute.HttpStatusCodeAttribute
        )
        status_code = int(status_code) if status_code is not None else 0

        if self._timeout_hit:
            self._apply_failure("The control server did not respond in time.")
        elif status_code == 404:
            # The admin has not created the QScan document yet. A missing
            # document is a valid unlocked state, not a server failure.
            self._apply_success(AppControlState())
        elif status_code == 200:
            try:
                payload = json.loads(bytes(reply.readAll()).decode("utf-8"))
                state = parse_control_document(payload)
            except Exception:
                self._apply_failure("The control server returned an invalid response.")
            else:
                self._apply_success(state)
        else:
            self._apply_failure(
                f"The control server returned HTTP {status_code or 'error'}."
            )

        reply.deleteLater()

        if self._manual_pending:
            self._manual_pending = False
            self._start_request()
        else:
            self._schedule_next()

    def _apply_success(self, state: AppControlState) -> None:
        changed = self._gate.apply_success(state)
        self._poll_seconds = clamp_poll_seconds(state.poll_seconds)
        self._last_error = ""
        self._emit(changed, f"locked={state.locked}")

    def _apply_failure(self, error: str) -> None:
        self._last_error = error
        changed = self._gate.apply_failure(error)
        self._emit(changed, f"error={error}")

    def _schedule_next(self) -> None:
        if not self._started:
            return
        seconds = (
            self._poll_seconds
            if self._gate.status == AccessStatus.UNLOCKED
            else BLOCKED_RETRY_SECONDS
        )
        self._poll_timer.start(max(1, seconds) * 1000)

    def _emit(self, changed: bool, detail: str) -> None:
        now = time.monotonic()
        status = self._gate.status
        should_log = (
            changed
            or (status != AccessStatus.UNLOCKED and now - self._last_log_at >= 60)
            or (status == AccessStatus.UNLOCKED and now - self._last_log_at >= 300)
        )
        if should_log:
            self._last_log_at = now
            self._log(f"status={status.value} {detail}")

        self.status_changed.emit(status, self._gate.message, self._last_error)

    @staticmethod
    def _log(line: str) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            path = DATA_DIR / "access.log"
            if path.exists() and path.stat().st_size > 256 * 1024:
                path.unlink()
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(f"[{datetime.now().isoformat()}] {line}\n")
        except Exception:
            pass
