import json
import sys
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PyQt6.QtWidgets import (
    QMainWindow, QTabWidget, QWidget, QVBoxLayout, QLabel, QStatusBar,
    QMessageBox, QStackedWidget
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QIcon

if not getattr(sys, 'frozen', False):
    sys.path.insert(0, str(Path(__file__).parent.parent))
from paths import BASE_DIR, DATA_DIR, ensure_data_dir
from .styles import get_theme_stylesheet, get_theme_palette, get_palette_dict, THEME_DARK, THEME_LIGHT
from .dashboard_tab import DashboardTab
from .review_tab import ReviewTab
from .settings_tab import SettingsTab
from .update_dialog import UpdateDialog
from .access_dialog import AccessOverlay
from .access_service import AccessControlService
from access_control import AccessStatus
from updater import UpdateCheckWorker
from version import __version__
from session import set_scan_info, derive_scan_info
from review_window import normalize_review_window


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        ensure_data_dir()
        self.config_path = str(DATA_DIR / "config.json")
        self._seed_config_if_needed()
        self.config = self._load_config()
        self._startup_checks_done = False
        self._update_info = None
        self._manual_update_check = False
        self._auto_update_prompt = False
        self._update_worker = None
        self._access_started = False
        self._access_service = None
        self._access_overlay = None
        self._last_access_status = AccessStatus.VERIFYING
        self._setup_ui()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._access_started:
            self._access_started = True
            self.tabs.setCurrentIndex(0)
            # Keep the main UI inert until the control server answers.
            self.tabs.setEnabled(False)
            QTimer.singleShot(0, self._start_access_control)

    def _start_access_control(self):
        if self._access_overlay is not None:
            return

        self._access_overlay = AccessOverlay(
            self.config.get("theme", THEME_LIGHT), self
        )
        self._access_overlay.check_requested.connect(self._on_access_check_requested)
        self._access_overlay.show_verifying()
        self.stack.addWidget(self._access_overlay)
        self.stack.setCurrentWidget(self._access_overlay)
        self.tabs.setEnabled(False)
        self.statusBar().hide()

        self._access_service = AccessControlService(self)
        self._access_service.status_changed.connect(self._on_access_status_changed)
        self._access_service.start()

    def _on_access_status_changed(self, status, message, error):
        if self._access_overlay is None:
            return

        if status == AccessStatus.UNLOCKED:
            self.stack.setCurrentWidget(self.tabs)
            self.tabs.setEnabled(True)
            self.statusBar().show()
            if not self._startup_checks_done:
                self._startup_checks_done = True
                QTimer.singleShot(0, self._run_startup_checks)
            self._last_access_status = status
            return

        self.tabs.setEnabled(False)
        self.statusBar().hide()
        if status != self._last_access_status and status in (
            AccessStatus.LOCKED,
            AccessStatus.UNVERIFIED,
        ):
            self._cancel_running_work()
        self._last_access_status = status

        if status == AccessStatus.LOCKED:
            self._access_overlay.show_locked(message)
        elif status == AccessStatus.UNVERIFIED:
            self._access_overlay.show_unverified(error)
        else:
            self._access_overlay.show_verifying()

        self.stack.setCurrentWidget(self._access_overlay)

    def _on_access_check_requested(self):
        if self._access_service is not None and self._access_overlay is not None:
            self._access_overlay.set_checking()
            self._access_service.check_now()

    def _cancel_running_work(self):
        try:
            if hasattr(self, "dashboard_tab"):
                self.dashboard_tab.cancel_pipeline()
                scan_worker = getattr(self.dashboard_tab, "_scan_worker", None)
                if scan_worker is not None and scan_worker.isRunning():
                    scan_worker.cancel()
        except Exception:
            pass

    def _run_startup_checks(self):
        if self._access_service is None or self._access_service.is_blocked:
            return

        # 1. First check if an unsaved session exists to restore
        restored = self.review_tab._restore_session_if_present()
        # 2. If no session was restored, check if first run setup is needed
        if not restored:
            self._check_first_run()
        if self.config.get("output_root") and self.review_tab.active_tab == "reviewed":
            self.review_tab._start_reviewed_scan()

        # 3. Check for app updates in the background after startup
        QTimer.singleShot(2500, self._check_for_updates_background)

    def _check_for_updates_background(self, manual: bool = False):
        if self._access_service is not None and self._access_service.is_blocked:
            return
        if self._update_worker and self._update_worker.isRunning():
            if manual:
                self._manual_update_check = True
            return
        self._manual_update_check = manual
        self._auto_update_prompt = not manual
        self.dashboard_tab.set_update_checking()
        if manual:
            self.statusBar().showMessage("Checking for updates...", 4000)
        self._update_worker = UpdateCheckWorker(current_ver=__version__, parent=self)
        self._update_worker.update_available.connect(self._on_update_available)
        self._update_worker.no_update.connect(self._on_update_none)
        self._update_worker.check_failed.connect(self._on_update_failed)
        self._update_worker.start()

    def _on_update_indicator_clicked(self):
        if self._update_info:
            self._show_update_dialog(*self._update_info)
        else:
            self._check_for_updates_background(manual=True)

    def _on_update_available(self, version_tag: str, notes: str, download_url: str):
        auto_prompt = self._auto_update_prompt
        self._auto_update_prompt = False
        self._update_info = (version_tag, notes, download_url)
        self.dashboard_tab.set_update_available(True, version_tag)
        self.statusBar().showMessage(
            f"Update {version_tag} is available — click the update icon to install",
            8000,
        )
        if self._manual_update_check:
            self._manual_update_check = False
            self._show_update_dialog(version_tag, notes, download_url)
        elif auto_prompt and not self._is_update_skipped(version_tag):
            QTimer.singleShot(
                0,
                lambda v=version_tag, n=notes, u=download_url:
                    self._show_update_dialog(v, n, u),
            )

    def _on_update_none(self):
        self._auto_update_prompt = False
        self._update_info = None
        self.dashboard_tab.set_update_available(False)
        if self._manual_update_check:
            self._manual_update_check = False
            self.statusBar().showMessage(
                f"You are up to date (v{__version__})", 5000
            )

    def _on_update_failed(self, err_msg: str):
        self._auto_update_prompt = False
        if self._update_info:
            self.dashboard_tab.set_update_available(True, self._update_info[0])
        else:
            self.dashboard_tab.set_update_available(False)
        if self._manual_update_check:
            self._manual_update_check = False
            self.statusBar().showMessage("Could not check for updates", 5000)

    def _show_update_dialog(self, version_tag: str, notes: str, download_url: str):
        if self._access_service is not None and self._access_service.is_blocked:
            return
        dialog = UpdateDialog(version_tag, notes, download_url, parent=self)
        dialog.exec()
        if not getattr(dialog, "update_started", False):
            self._record_update_skip(version_tag)

    def _is_update_skipped(self, version_tag: str) -> bool:
        if self.config.get("skipped_update_version") != version_tag:
            return False
        raw = self.config.get("skipped_update_at")
        if not raw:
            return False
        try:
            when = datetime.fromisoformat(raw)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return datetime.now(timezone.utc) - when < timedelta(hours=24)
        except Exception:
            return False

    def _record_update_skip(self, version_tag: str):
        self.config["skipped_update_version"] = version_tag
        self.config["skipped_update_at"] = datetime.now(timezone.utc).isoformat()
        try:
            self.dashboard_tab._save_config()
        except Exception:
            pass

    def _setup_ui(self):
        self.setWindowTitle(f"Lumeed QScan v{__version__}")
        self.setMinimumSize(1000, 700)
        self.resize(1200, 800)

        icon_path = BASE_DIR / "Lumeed Logo.png"
        if icon_path.exists():
            icon = QIcon(str(icon_path))
            self.setWindowIcon(icon)
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
            if app:
                app.setWindowIcon(icon)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabPosition(QTabWidget.TabPosition.North)

        self.dashboard_tab = DashboardTab(self.config)
        self.review_tab = ReviewTab(self.config)
        self.settings_tab = SettingsTab(self.config)

        # Let the dashboard read the review backlog for the processing window.
        self.dashboard_tab.review_tab = self.review_tab

        self.settings_tab.theme_changed.connect(self.apply_theme)
        self.settings_tab.review_leverage_changed.connect(
            self.dashboard_tab.set_review_leverage
        )
        self.settings_tab.update_found.connect(self._on_update_available)
        self.settings_tab.update_none.connect(self._on_update_none)

        self.dashboard_tab.pipeline_started.connect(self.review_tab.clear_all)
        self.dashboard_tab.doc_update.connect(self.review_tab.add_doc)
        self.dashboard_tab.pipeline_finished.connect(self._on_pipeline_finished)
        self.dashboard_tab.state_changed.connect(self._sync_scan_to_session)
        self.dashboard_tab.update_clicked.connect(self._on_update_indicator_clicked)
        self.review_tab.session_restored.connect(self._on_session_restored)

        self.tabs.addTab(self.dashboard_tab, "Dashboard")
        self.tabs.addTab(self.review_tab, "Review")
        self.tabs.addTab(self.settings_tab, "Settings")

        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.tabs)
        layout.addWidget(self.stack)

        self.apply_theme(self.config.get("theme", THEME_LIGHT))

        self.statusBar().showMessage("Ready")

    def apply_theme(self, theme_name: str):
        self.config["theme"] = theme_name
        stylesheet = get_theme_stylesheet(theme_name)
        palette = get_theme_palette(theme_name)

        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app:
            app.setStyleSheet(stylesheet)
            app.setPalette(palette)
        else:
            self.setStyleSheet(stylesheet)
            self.setPalette(palette)

        self.tabs.setStyleSheet(stylesheet)

        if hasattr(self, "dashboard_tab"):
            self.dashboard_tab.apply_theme(theme_name)
        if hasattr(self, "review_tab"):
            self.review_tab.apply_theme(theme_name)
        if hasattr(self, "settings_tab"):
            self.settings_tab.apply_theme(theme_name)
        if self._access_overlay is not None:
            self._access_overlay.apply_theme(theme_name)
        if self.statusBar():
            p = get_palette_dict(theme_name)
            self.statusBar().setStyleSheet(f"background-color: {p['bg_window']}; color: {p['text_secondary']}; font-weight: 500; border-top: 1px solid {p['border']};")

    def _seed_config_if_needed(self):
        data_cfg = Path(self.config_path)
        resource_cfg = BASE_DIR / "config.json"
        if not resource_cfg.exists():
            return
        if not data_cfg.exists():
            try:
                data_cfg.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(resource_cfg, data_cfg)
            except Exception:
                pass
            return
        # Merge missing keys from the resource config into an existing user
        # config so new sections (e.g. added providers) appear without
        # overwriting saved user values.
        try:
            with open(resource_cfg, "r", encoding="utf-8") as f:
                defaults = json.load(f)
            with open(data_cfg, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            changed = False
            for key, value in defaults.items():
                if key not in user_cfg:
                    user_cfg[key] = value
                    changed = True
                elif isinstance(value, dict) and isinstance(user_cfg[key], dict):
                    for sub_key, sub_val in value.items():
                        if sub_key not in user_cfg[key]:
                            user_cfg[key][sub_key] = sub_val
                            changed = True
            if changed:
                with open(data_cfg, "w", encoding="utf-8") as f:
                    json.dump(user_cfg, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _load_config(self) -> dict:
        defaults = {
            "input_root": "",
            "output_root": "",
            "flagged_root": "",
            "division_code": "155",
            "first_run_completed": True,
            "confidence_threshold": 85,
            "company_confidence_threshold": 90,
            "page_index": 0,
            "earliest_year": 1950,
            "ocr_engine": "tesseract",
            "ocr_timeout_sec": 120,
            "ocr_text_page_limit": 3,
            "doc_stall_timeout_sec": 300,
            "theme": "Light Mode",
            "enable_qc": True,
            "enable_docsep_removal": True,
            "enable_blank_removal": True,
            "qc_blank_threshold": 1.5,
            "qc_rotation_threshold": 65,
            "qc_rotation_enabled": False,
            "rename_enabled": False,
            "document_date_enabled": False,
            "use_file_modified_date": False,
            "audit_enabled": True,
            "render_dpi": 200,
            "max_workers": 2,
            "gpu_mode": "cpu",
            "remote_gpu_url": "",
            "enhance_enabled": True,
            "enhance_dpi": 0,
            "enhance_sat_threshold": 15,
            "enhance_color_pct": 2.0,
            "enhance_bw_clahe_clip": 2.0,
            "enhance_bw_clahe_tile": 8,
            "enhance_denoise_strength": 5,
            "enhance_denoise_template": 7,
            "enhance_denoise_search": 21,
            "enhance_sharpen_amount": 1.0,
            "enhance_sharpen_blur": 1.0,
            "enhance_white_point": 98.0,
            "enhance_color_clahe_clip": 2.0,
            "enhance_color_clahe_tile": 8,
            "auto_save_enabled": False,
            "batch_size": 50,
            "review_window_high": 50,
            "review_window_low": 10,
            "output_layout": "flat",
        }
        if Path(self.config_path).exists():
            try:
                with open(self.config_path, "r") as f:
                    defaults.update(json.load(f))
            except Exception:
                pass
        normalize_review_window(defaults)
        return defaults

    def _on_tab_changed(self, index):
        self.statusBar().showMessage(f"Tab: {self.tabs.tabText(index)}")
        tab_name = self.tabs.tabText(index)
        if tab_name == "Review":
            self.review_tab.refresh_completer()
            # The Settings tab can toggle the Document date corrector off.
            self.review_tab.apply_date_setting()

    def _check_first_run(self):
        if not self.config.get("first_run_completed", False):
            self.config["first_run_completed"] = True
            self.tabs.setCurrentIndex(0)
            QMessageBox.information(
                self,
                "Welcome — First Run Setup",
                "Lumeed QScan needs file paths configured before use.\n\n"
                "Please set your Input Root and Output Root folders\n"
                "on the Dashboard tab to begin.",
            )
            # Persist that first run has been acknowledged
            self.dashboard_tab._save_config()
        self.tabs.setCurrentIndex(0)

    def closeEvent(self, event):
        if self._access_service is not None:
            self._access_service.stop()

        # Guarantee unsaved session is safely persisted before closing
        try:
            if hasattr(self, "review_tab"):
                self.review_tab._flush_indexes()
                self.review_tab._save_session_now()
        except Exception:
            pass
        super().closeEvent(event)

    def _on_pipeline_finished(self):
        if self._access_service is not None and self._access_service.is_blocked:
            return
        if hasattr(self, "review_tab"):
            self.review_tab._start_reviewed_scan()
            if self.review_tab.active_tab != "reviewed":
                self.review_tab._on_auto_refresh()

    def _sync_scan_to_session(self):
        state = self.dashboard_tab.get_scan_state()
        if state and state.get("plan"):
            set_scan_info(state)
            self.review_tab._schedule_session_save()
        else:
            set_scan_info(None)
            self.review_tab._schedule_session_save()

    def _on_session_restored(self, snap):
        dashboard_data = (snap or {}).get("dashboard", {})
        if dashboard_data and hasattr(self, "dashboard_tab"):
            in_root = dashboard_data.get("input_root", "")
            out_root = dashboard_data.get("output_root", "")
            self.dashboard_tab.input_var.setText(in_root)
            self.dashboard_tab.output_var.setText(out_root)
            self.config["input_root"] = in_root
            self.config["output_root"] = out_root
            self.config["flagged_root"] = dashboard_data.get("flagged_root", "")
        scan = derive_scan_info(snap)
        if scan and ((scan.get("plan") or scan.get("processed"))):
            self.dashboard_tab.resume_scan(scan, self.review_tab)
