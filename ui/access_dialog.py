"""Modal access screen for the Lumeed QScan kill switch."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QEvent, pyqtSignal
from PyQt6.QtGui import QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from paths import BASE_DIR
from version import __version__
from .styles import THEME_LIGHT, get_palette_dict


class AccessDialog(QDialog):
    """Full modal screen shown while access is being verified or blocked."""

    check_requested = pyqtSignal()

    def __init__(self, theme: str = THEME_LIGHT, parent=None):
        super().__init__(parent)
        self._allow_close = False
        self._theme = theme
        self._setup_ui()
        self.apply_theme(theme)
        self.show_verifying()

    def _setup_ui(self) -> None:
        self.setWindowTitle("Lumeed QScan — Access")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setMinimumSize(580, 450)
        self.resize(620, 500)

        icon_path = BASE_DIR / "Lumeed Logo.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)

        card = QFrame()
        card.setObjectName("accessCard")
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(32, 28, 32, 24)
        layout.setSpacing(12)

        logo_path = BASE_DIR / "Lumeed Logo.png"
        if logo_path.exists():
            logo = QLabel()
            pixmap = QPixmap(str(logo_path))
            if not pixmap.isNull():
                logo.setPixmap(
                    pixmap.scaled(
                        64,
                        64,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
                layout.addWidget(logo)

        self.eyebrow = QLabel("LUMEED ACCESS")
        self.eyebrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.eyebrow)

        self.title_label = QLabel("Checking access…")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        self.message_label = QLabel("")
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setMinimumHeight(52)
        layout.addWidget(self.message_label)

        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedHeight(5)
        self.busy_bar.setTextVisible(False)
        layout.addWidget(self.busy_bar)

        self.detail_label = QLabel("")
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.detail_label)

        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)

        self.close_btn = QPushButton("Close application")
        self.close_btn.setFixedHeight(34)
        self.close_btn.clicked.connect(self._on_close_app)
        buttons.addWidget(self.close_btn)

        self.check_btn = QPushButton("Check again")
        self.check_btn.setObjectName("accent")
        self.check_btn.setFixedHeight(34)
        self.check_btn.clicked.connect(self._on_check_clicked)
        buttons.addWidget(self.check_btn)

        layout.addLayout(buttons)

        self.version_label = QLabel(f"Lumeed QScan v{__version__}")
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.version_label)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        p = get_palette_dict(theme)

        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {p['bg_window']};
            }}
            QFrame#accessCard {{
                background-color: {p['bg_surface']};
                border: 1px solid {p['border']};
                border-radius: 14px;
            }}
            """
        )

        self.eyebrow.setStyleSheet(
            f"color: {p['text_faint']}; font-size: 8pt; "
            "font-weight: 700; letter-spacing: 2px; background: transparent;"
        )
        self.title_label.setStyleSheet(
            f"color: {p['text_main']}; font-size: 20pt; "
            "font-weight: 700; background: transparent;"
        )
        self.message_label.setStyleSheet(
            f"color: {p['text_secondary']}; font-size: 10pt; "
            "background: transparent;"
        )
        self.detail_label.setStyleSheet(
            f"color: {p['text_faint']}; font-size: 8.5pt; "
            "background: transparent;"
        )
        self.version_label.setStyleSheet(
            f"color: {p['text_faint']}; font-size: 8pt; background: transparent;"
        )

    def show_verifying(self) -> None:
        self._allow_close = False
        self.title_label.setText("Checking access…")
        self.message_label.setText(
            "Verifying this copy of Lumeed QScan with the Lumeed control service."
        )
        self.detail_label.setText("")
        self.busy_bar.show()
        self.check_btn.hide()
        self.close_btn.show()
        self.check_btn.setText("Check again")
        self.check_btn.setEnabled(True)

    def show_locked(self, message: str) -> None:
        self._allow_close = False
        self.title_label.setText("Application locked")
        self.message_label.setText(message)
        self.detail_label.setText(
            "Unlocking happens automatically after the administrator restores access."
        )
        self.busy_bar.hide()
        self.check_btn.show()
        self.check_btn.setEnabled(True)
        self.check_btn.setText("Check again")
        self.close_btn.show()

    def show_unverified(self, error: str) -> None:
        self._allow_close = False
        self.title_label.setText("Unable to verify access")
        self.message_label.setText(
            "Internet access is required to confirm this application's status. "
            "Connect to the network, then try again."
        )
        self.detail_label.setText(
            f"Last error: {error}" if error else "The control server could not be reached."
        )
        self.busy_bar.hide()
        self.check_btn.show()
        self.check_btn.setEnabled(True)
        self.check_btn.setText("Check again")
        self.close_btn.show()

    def show_unlocked(self) -> None:
        self._allow_close = True
        self.accept()

    def allow_close(self) -> None:
        self._allow_close = True

    def set_checking(self) -> None:
        self.check_btn.setEnabled(False)
        self.check_btn.setText("Checking…")
        self.busy_bar.show()
        self.detail_label.setText("Checking…")

    def _on_check_clicked(self) -> None:
        self.set_checking()
        self.check_requested.emit()

    def _on_close_app(self) -> None:
        self._allow_close = True
        parent = self.parent()
        if parent is not None:
            parent.close()
        else:
            app = QApplication.instance()
            if app is not None:
                app.quit()

    def closeEvent(self, event) -> None:
        if not self._allow_close:
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self) -> None:
        if not self._allow_close:
            return
        super().reject()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._cover_parent()
        parent = self.parent()
        if parent is not None:
            parent.installEventFilter(self)
        self.raise_()
        self.activateWindow()

    def _cover_parent(self) -> None:
        parent = self.parent()
        if parent is None:
            return
        try:
            self.setGeometry(parent.frameGeometry())
        except Exception:
            pass

    def eventFilter(self, obj, event):
        if (
            obj is self.parent()
            and self.isVisible()
            and event.type() in (QEvent.Type.Resize, QEvent.Type.Move)
        ):
            self._cover_parent()
        return super().eventFilter(obj, event)
