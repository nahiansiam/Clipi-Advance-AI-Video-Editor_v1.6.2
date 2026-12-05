"""Clipi branded graphical installer and uninstaller (Windows / PySide6)."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

try:
    from installer_core import (
        APP_VERSION, disk_space,
        format_bytes, inspect_payload, install_application, is_clipi_running,
        create_desktop_shortcut, legacy_inno_install_path, registered_install_dir,
        uninstall_application, validate_install_location,
    )
except ImportError:  # running as installer.installer_gui
    from .installer_core import (
        APP_VERSION, disk_space,
        format_bytes, inspect_payload, install_application, is_clipi_running,
        create_desktop_shortcut, legacy_inno_install_path, registered_install_dir,
        uninstall_application, validate_install_location,
    )

BG = "#08090c"
PANEL = "#111317"
PANEL_2 = "#171a20"
ORANGE = "#ff8a00"
GOLD = "#ffc400"
RED = "#ff3b1f"
WHITE = "#f7f7f8"
MUTED = "#a6a9b0"
BORDER = "#34363b"
GREEN = "#23c55e"


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return base / relative


def default_install_path() -> Path:
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    return Path(program_files) / "Clipi"


def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def make_label(text: str, object_name: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    if object_name:
        label.setObjectName(object_name)
    return label


def make_card(icon: str, title: str, description: str) -> QFrame:
    card = QFrame()
    card.setObjectName("featureCard")
    row = QHBoxLayout(card)
    row.setContentsMargins(16, 12, 16, 12)
    row.setSpacing(14)
    icon_label = QLabel(icon)
    icon_label.setObjectName("featureIcon")
    icon_label.setFixedSize(54, 54)
    icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    copy = QVBoxLayout()
    copy.setSpacing(3)
    heading = make_label(title)
    heading.setObjectName("cardTitle")
    detail = make_label(description)
    detail.setObjectName("cardDescription")
    copy.addWidget(heading)
    copy.addWidget(detail)
    row.addWidget(icon_label)
    row.addLayout(copy, 1)
    return card


class BrandSidebar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("brandSidebar")
        self.setFixedWidth(252)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 28, 18, 20)
        layout.setSpacing(10)
        layout.addSpacing(10)
        self.logo = QLabel()
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(resource_path("assets/clipi_logo_reference.png")))
        if not pixmap.isNull():
            self.logo.setPixmap(pixmap.scaled(202, 202, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.logo.setMinimumHeight(190)
        layout.addWidget(self.logo)
        brand = make_label("Clipi")
        brand.setObjectName("brandWordmark")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(brand)
        ai = make_label("Advanced AI Video Editor")
        ai.setObjectName("brandTagline")
        ai.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(ai)
        line = QFrame()
        line.setFixedHeight(2)
        line.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #ff6a00,stop:0.5 #ffd000,stop:1 #ff2600); border:0;")
        layout.addWidget(line)
        layout.addStretch(3)
        version = make_label(f"Clipi v{APP_VERSION}")
        version.setObjectName("sidebarVersion")
        layout.addWidget(version)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Subtle warm ambient wash and the orange ribbon used in the approved reference.
        painter.fillRect(self.rect(), QColor("#0b0d12"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 122, 0, 24))
        painter.drawEllipse(-120, 250, 420, 220)
        painter.setBrush(QColor(255, 168, 0, 18))
        painter.drawEllipse(-95, 375, 420, 210)
        painter.setPen(QColor(255, 138, 0, 70))
        painter.drawArc(-150, 390, 470, 190, 15 * 16, 145 * 16)
        painter.setPen(QColor(255, 196, 0, 42))
        painter.drawArc(-130, 430, 500, 150, 10 * 16, 150 * 16)


class Stepper(QWidget):
    STEPS = ("WELCOME", "LOCATION", "PERMISSIONS", "INSTALL", "COMPLETE")

    def __init__(self):
        super().__init__()
        self.layout_row = QHBoxLayout(self)
        self.layout_row.setContentsMargins(0, 4, 0, 10)
        self.layout_row.setSpacing(0)
        self.items = []
        for name in self.STEPS:
            item = QWidget()
            col = QVBoxLayout(item)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(5)
            circle = QLabel("○")
            circle.setObjectName("stepCircle")
            circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label = QLabel(name)
            label.setObjectName("stepLabel")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(circle)
            col.addWidget(label)
            self.layout_row.addWidget(item, 1)
            self.items.append((circle, label))
        self.set_current(0)

    def set_current(self, current: int):
        for index, (circle, label) in enumerate(self.items):
            if index < current:
                circle.setText("✓")
                circle.setStyleSheet("color:#ffb000; font-size:20px; font-weight:800;")
                label.setStyleSheet("color:#d8a33b; font-size:10px; font-weight:700;")
            elif index == current:
                circle.setText("●")
                circle.setStyleSheet("color:#ff9a00; font-size:19px; font-weight:900;")
                label.setStyleSheet("color:#ffc000; font-size:10px; font-weight:800;")
            else:
                circle.setText("○")
                circle.setStyleSheet("color:#6e7178; font-size:19px;")
                label.setStyleSheet("color:#a6a9b0; font-size:10px;")


class Worker(QObject):
    progress = Signal(int, str)
    done = Signal(bool, str, object)

    def __init__(self, mode: str, **kwargs):
        super().__init__()
        self.mode = mode
        self.kwargs = kwargs
        self.cancel_event = threading.Event()

    def cancel(self):
        self.cancel_event.set()

    def run(self):
        try:
            if self.mode == "install":
                result = install_application(
                    self.kwargs["payload_zip"], self.kwargs["uninstaller_exe"],
                    self.kwargs["install_dir"], self.kwargs["create_desktop"],
                    self.progress.emit, self.cancel_event,
                )
            else:
                result = uninstall_application(
                    self.kwargs["install_dir"], self.progress.emit, self.cancel_event,
                )
            self.done.emit(True, "", result)
        except Exception as exc:
            self.done.emit(False, str(exc), None)


class SplashWindow(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(500, 310)
        self.setObjectName("splashWindow")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(7)
        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(resource_path("assets/clipi_logo_reference.png")))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(158, 158, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(logo)
        title = make_label("Launching Clipi...")
        title.setObjectName("splashTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        subtitle = make_label("Advanced AI Video Editor  •  v1.6.2")
        subtitle.setObjectName("splashSubtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        self.spinner = QLabel("◌")
        self.spinner.setObjectName("spinner")
        self.spinner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.spinner)
        self._spin = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate)
        self.timer.start(90)
        self._center()

    def _center(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)

    def _animate(self):
        glyphs = ("◌", "◔", "◑", "◕", "●", "◕", "◑", "◔")
        self.spinner.setText(glyphs[self._spin % len(glyphs)])
        self._spin += 1


class InstallerWindow(QMainWindow):
    def __init__(self, mode: str = "install"):
        super().__init__()
        self.mode = mode
        self.install_dir = default_install_path()
        if mode == "uninstall":
            current_dir = Path(sys.executable).resolve().parent
            if (current_dir / ".clipi_install_manifest.json").is_file():
                self.install_dir = current_dir
            else:
                self.install_dir = registered_install_dir() or current_dir
        self.required_bytes = 0
        self.payload_zip = resource_path("payload/Clipi_payload.zip")
        self.uninstaller_exe = resource_path("payload/uninstaller.exe")
        self.worker_thread = None
        self.worker = None
        self.splash = None
        self.setWindowTitle("Clipi Setup" if mode == "install" else "Clipi Uninstaller")
        icon_path = resource_path("assets/clipi.ico")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setMinimumSize(920, 610)
        self.resize(1080, 690)
        self._build_ui()
        self._apply_style()
        if mode == "install":
            self._inspect_payload()
        else:
            self._show_uninstall_welcome()

    def showEvent(self, event):
        super().showEvent(event)
        if os.name == "nt":
            try:
                import ctypes
                hwnd = ctypes.c_void_p(int(self.winId()))
                value = ctypes.c_int(1)
                dwm = ctypes.windll.dwmapi
                # Prefer the current Windows attribute, then the Windows 10 fallback.
                result = dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
                if result != 0:
                    dwm.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(value), ctypes.sizeof(value))
                border = ctypes.c_uint(0x00008AFF)  # Clipi orange (COLORREF).
                dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
            except Exception:
                pass

    def _build_ui(self):
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = BrandSidebar()
        root.addWidget(self.sidebar)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(34, 18, 34, 18)
        right_layout.setSpacing(10)
        self.stepper = Stepper()
        right_layout.addWidget(self.stepper)
        self.pages = QStackedWidget()
        right_layout.addWidget(self.pages, 1)
        footer = QFrame()
        footer.setObjectName("footer")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 10, 0, 0)
        self.footer_version = make_label(f"Clipi v{APP_VERSION}")
        self.footer_version.setObjectName("footerVersion")
        footer_layout.addWidget(self.footer_version)
        footer_layout.addStretch(1)
        self.back_button = QPushButton("‹  Back")
        self.back_button.setObjectName("secondaryButton")
        self.back_button.clicked.connect(self.go_back)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("secondaryButton")
        self.cancel_button.clicked.connect(self.cancel_action)
        self.primary_button = QPushButton("Continue  ›")
        self.primary_button.setObjectName("primaryButton")
        self.primary_button.clicked.connect(self.go_next)
        footer_layout.addWidget(self.back_button)
        footer_layout.addWidget(self.cancel_button)
        footer_layout.addWidget(self.primary_button)
        right_layout.addWidget(footer)
        root.addWidget(right, 1)
        self.setCentralWidget(central)

        self.welcome_page = self._build_welcome_page()
        self.location_page = self._build_location_page()
        self.permission_page = self._build_permission_page()
        self.ready_page = self._build_ready_page()
        self.progress_page = self._build_progress_page()
        self.complete_page = self._build_complete_page()
        for page in (self.welcome_page, self.location_page, self.permission_page, self.ready_page, self.progress_page, self.complete_page):
            self.pages.addWidget(page)
        self._set_page(0)

    def _page_layout(self, title: str, subtitle: str | None = None):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 14, 4, 12)
        layout.setSpacing(14)
        heading = make_label(title, "pageTitle")
        layout.addWidget(heading)
        if subtitle:
            sub = make_label(subtitle, "pageSubtitle")
            layout.addWidget(sub)
        return page, layout

    def _build_welcome_page(self):
        page, layout = self._page_layout("Welcome to Clipi Setup", "Install Clipi v1.6.2 on your Windows PC in just a few steps.")
        layout.addSpacing(8)
        layout.addWidget(make_card("✦", "AI-powered video editing", "Create, edit, and enhance videos with the power of AI."))
        layout.addWidget(make_card("▣", "Local-first media processing", "Your original videos and audio stay on your device."))
        layout.addWidget(make_card("◇", "Professional creative workspace", "A powerful, efficient editing environment for your projects."))
        layout.addStretch(1)
        return page

    def _build_location_page(self):
        page, layout = self._page_layout("Choose Installation Location", "Select the folder where you want to install Clipi.")
        row = QHBoxLayout()
        self.location_edit = QLineEdit(str(self.install_dir))
        self.location_edit.setObjectName("pathInput")
        self.location_edit.textChanged.connect(self._update_space_info)
        self.browse_button = QPushButton("Browse...")
        self.browse_button.setObjectName("secondaryButton")
        self.browse_button.clicked.connect(self.browse_location)
        row.addWidget(self.location_edit, 1)
        row.addWidget(self.browse_button)
        layout.addSpacing(12)
        layout.addLayout(row)
        info = QFrame()
        info.setObjectName("infoPanel")
        info_layout = QVBoxLayout(info)
        self.required_label = make_label("Required space: Calculating...")
        self.available_label = make_label("Available space: Checking...")
        self.space_status = make_label("")
        self.space_status.setObjectName("statusText")
        self.legacy_note = make_label("")
        self.legacy_note.setObjectName("statusText")
        legacy = legacy_inno_install_path()
        if legacy and Path(self.location_edit.text()).resolve() != legacy.resolve():
            self.legacy_note.setText(f"An older Clipi installation was found at {legacy}. Choose that folder to upgrade it, or uninstall it first.")
            self.legacy_note.setStyleSheet(f"color:{GOLD}; font-weight:650;")
        info_layout.addWidget(self.required_label)
        info_layout.addWidget(self.available_label)
        info_layout.addWidget(self.space_status)
        info_layout.addWidget(self.legacy_note)
        layout.addWidget(info)
        layout.addStretch(1)
        return page

    def _build_permission_page(self):
        page, layout = self._page_layout("Permissions & Installation Access", "Review the installation actions before continuing.")
        layout.addWidget(make_card("▣", "Copy application files", "The installer will copy Clipi files to the selected installation folder."))
        layout.addWidget(make_card("⚙", "Create application folders", "Required program folders and Start Menu shortcuts will be created."))
        layout.addWidget(make_card("⬆", "Windows administrator access", "Windows User Account Control (UAC) authorizes protected installation changes."))
        self.uac_label = make_label("Windows administrator access: " + ("Granted" if is_admin() else "Not granted"))
        self.uac_label.setObjectName("statusText")
        layout.addWidget(self.uac_label)
        self.agree_checkbox = QCheckBox("I agree to install Clipi on this Windows PC and create the required application files.")
        self.agree_checkbox.setObjectName("agreementCheck")
        self.agree_checkbox.stateChanged.connect(self._update_navigation)
        layout.addWidget(self.agree_checkbox)
        layout.addStretch(1)
        return page

    def _build_ready_page(self):
        page, layout = self._page_layout("Ready to Install Clipi", "Setup is ready to install Clipi v1.6.2 on your computer.")
        panel = QFrame()
        panel.setObjectName("infoPanel")
        grid = QVBoxLayout(panel)
        self.summary_app = make_label("Application: Clipi v1.6.2")
        self.summary_location = make_label("")
        self.summary_required = make_label("")
        self.summary_available = make_label("")
        self.summary_type = make_label("Installation type: Standard installation")
        for item in (self.summary_app, self.summary_location, self.summary_required, self.summary_available, self.summary_type):
            item.setObjectName("summaryLine")
            grid.addWidget(item)
        layout.addSpacing(14)
        layout.addWidget(panel)
        layout.addStretch(1)
        return page

    def _build_progress_page(self):
        page, layout = self._page_layout("Installing Clipi...", "Please wait while Setup installs Clipi v1.6.2 on your computer.")
        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(resource_path("assets/clipi_logo_reference.png")))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(145, 145, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(logo)
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("installProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)
        self.progress_status = make_label("Preparing installation...")
        self.progress_status.setObjectName("progressStatus")
        layout.addWidget(self.progress_status)
        self.progress_path = make_label("")
        self.progress_path.setObjectName("progressPath")
        layout.addWidget(self.progress_path)
        layout.addStretch(1)
        return page

    def _build_complete_page(self):
        page, layout = self._page_layout("Installation Complete!", "Clipi v1.6.2 has been successfully installed on your computer.")
        success = make_label("✓")
        success.setObjectName("successMark")
        success.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(success)
        self.launch_checkbox = QCheckBox("Launch Clipi now")
        self.launch_checkbox.setChecked(True)
        self.desktop_checkbox = QCheckBox("Create Desktop Shortcut")
        self.desktop_checkbox.setChecked(True)
        self.launch_checkbox.setObjectName("agreementCheck")
        self.desktop_checkbox.setObjectName("agreementCheck")
        layout.addWidget(self.launch_checkbox, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.desktop_checkbox, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        return page

    def _apply_style(self):
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background:{BG}; color:{WHITE}; font-family:'Segoe UI'; font-size:13px; }}
            QLabel {{ background: transparent; }}
            #brandSidebar {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #0b0d12, stop:0.62 #120d09, stop:1 #120a06); border-right:1px solid #4b2708; }}
            #brandWordmark {{ background:transparent; font-size:38px; font-weight:800; font-style:italic; color:#fff7ea; letter-spacing:0.3px; padding-top:6px; }}
            #brandTagline {{ background:transparent; color:#ffd78b; font-size:13px; font-weight:600; padding-bottom:2px; }}
            #sidebarVersion, #footerVersion {{ color:#9b9da4; font-size:12px; }}
            #pageTitle {{ font-size:31px; font-weight:750; color:#f7f7f8; }}
            #pageSubtitle {{ font-size:16px; color:#b6b8bf; }}
            #featureCard, #infoPanel {{ background:{PANEL}; border:1px solid #202329; border-radius:14px; }}
            #featureIcon {{ background:#17191e; color:#ffad00; border:1px solid #3c3326; border-radius:12px; font-size:27px; font-weight:700; }}
            #cardTitle {{ font-size:16px; font-weight:700; color:#f6f6f7; }}
            #cardDescription {{ color:#aeb0b7; font-size:12px; }}
            #pathInput {{ background:#171a20; border:1px solid #5a3a15; border-radius:8px; padding:12px; color:#ffffff; selection-background-color:#ff9900; }}
            #summaryLine {{ color:#eeeeef; font-size:14px; padding:7px; }}
            #statusText {{ color:#ffbd36; font-weight:650; padding:7px; }}
            #progressStatus {{ color:#eeeeef; font-size:14px; font-weight:650; }}
            #progressPath {{ color:#9699a1; font-size:11px; }}
            #footer {{ border-top:1px solid #24262c; }}
            QPushButton {{ min-height:40px; min-width:102px; border-radius:10px; padding:0 17px; font-size:13px; font-weight:650; }}
            #primaryButton {{ color:#14100a; border:1px solid #ffb000; background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffd000,stop:0.48 #ff9b00,stop:1 #ff5b00); }}
            #primaryButton:hover {{ background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #ffe15c,stop:0.48 #ffb21e,stop:1 #ff762b); }}
            #primaryButton:disabled {{ background:#4b4030; color:#9a8b75; border-color:#5a4a32; }}
            #secondaryButton {{ color:#eeeeef; background:#1a1c21; border:1px solid #44474e; }}
            #secondaryButton:hover {{ background:#272a31; border-color:#9c6a2b; }}
            QCheckBox {{ spacing:10px; color:#e6e6e8; padding:8px; }}
            QCheckBox::indicator {{ width:17px; height:17px; border-radius:4px; border:1px solid #777b83; background:#17191e; }}
            QCheckBox::indicator:checked {{ background:#ff9b00; border:1px solid #ffbd36; }}
            #installProgress {{ height:18px; border:1px solid #3b3d43; border-radius:9px; background:#17191e; text-align:center; color:white; font-weight:700; }}
            #installProgress::chunk {{ border-radius:8px; background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #ff6b00,stop:0.5 #ffc400,stop:1 #ff5a00); }}
            #successMark {{ color:#32d36b; font-size:76px; font-weight:800; }}
            #splashWindow {{ background:#08090c; border:2px solid #ff8a00; border-radius:18px; }}
            #splashTitle {{ font-size:22px; font-weight:750; color:#ffffff; }}
            #splashSubtitle {{ color:#b3b5bb; }}
            #spinner {{ color:#ffab00; font-size:34px; }}
        """)

    def _inspect_payload(self):
        try:
            payload_bytes, _ = inspect_payload(self.payload_zip)
            self.required_bytes = 2 * (payload_bytes + self.uninstaller_exe.stat().st_size)
        except Exception as exc:
            self.required_bytes = 0
            QMessageBox.critical(self, "Setup package error", str(exc))
            self.primary_button.setEnabled(False)
        self._update_space_info()

    def _update_space_info(self, *_):
        if not hasattr(self, "required_label"):
            return
        self.required_label.setText(f"Required space: {format_bytes(self.required_bytes)}")
        legacy = legacy_inno_install_path()
        if legacy and Path(self.location_edit.text()).resolve() == legacy.resolve():
            self.legacy_note.setText("The previous Clipi installation will be upgraded in this folder.")
        elif legacy:
            self.legacy_note.setText(f"An older Clipi installation was found at {legacy}. Choose that folder to upgrade it, or uninstall it first.")
        else:
            self.legacy_note.setText("")
        try:
            path = Path(self.location_edit.text().strip() or str(self.install_dir))
            free, _ = disk_space(path)
            self.available_label.setText(f"Available space: {format_bytes(free)}")
            enough = free >= self.required_bytes + 100 * 1024 * 1024
            self.space_status.setText("✓ Enough storage available" if enough else "Not enough free storage for installation")
            self.space_status.setStyleSheet(f"color:{GREEN if enough else RED}; font-weight:700;")
        except Exception as exc:
            self.available_label.setText("Available space: Unavailable")
            self.space_status.setText(str(exc))
            self.space_status.setStyleSheet(f"color:{RED};")

    def browse_location(self):
        selected = QFileDialog.getExistingDirectory(self, "Choose Clipi Installation Folder", self.location_edit.text())
        if selected:
            self.location_edit.setText(str(Path(selected) / "Clipi" if Path(selected).name.lower() != "clipi" else Path(selected)))

    def _set_page(self, index: int):
        self.pages.setCurrentIndex(index)
        step_index = 3 if index == 4 else (4 if index >= 5 else index)
        self.stepper.set_current(step_index)
        self.back_button.setVisible(index in (1, 2, 3))
        self.cancel_button.setVisible(index in (0, 1, 2, 3, 4))
        if index == 0:
            self.primary_button.setText("Continue  ›")
            self.primary_button.setEnabled(True)
            self.cancel_button.setEnabled(True)
            self.back_button.setEnabled(False)
        elif index == 1:
            self.primary_button.setText("Next  ›")
            self.primary_button.setEnabled(True)
            self.cancel_button.setEnabled(True)
            self.back_button.setEnabled(True)
        elif index == 2:
            self.primary_button.setText("Agree & Continue  ›")
            self.primary_button.setEnabled(self.agree_checkbox.isChecked())
            self.cancel_button.setEnabled(True)
            self.back_button.setEnabled(True)
        elif index == 3:
            self.primary_button.setText("Install Clipi  ↓")
            self.primary_button.setEnabled(True)
            self.cancel_button.setEnabled(True)
            self.back_button.setEnabled(True)
        elif index == 4:
            self.primary_button.setText("Installing...")
            self.primary_button.setEnabled(False)
            self.cancel_button.setEnabled(True)
            self.back_button.setEnabled(False)
            self.cancel_button.setText("Cancel")
        else:
            self.primary_button.setText("Finish")
            self.primary_button.setEnabled(True)

    def _update_navigation(self, *_):
        if self.pages.currentIndex() == 2:
            self.primary_button.setEnabled(self.agree_checkbox.isChecked())

    def go_back(self):
        index = self.pages.currentIndex()
        if index > 0 and index < 4:
            self._set_page(index - 1)

    def go_next(self):
        index = self.pages.currentIndex()
        if index == 0:
            self._set_page(1)
        elif index == 1:
            legacy = legacy_inno_install_path()
            selected = Path(self.location_edit.text().strip())
            if legacy and selected.resolve() != legacy.resolve():
                QMessageBox.warning(self, "Existing Clipi installation", f"An older Clipi installation was found at:\n{legacy}\n\nChoose that folder to upgrade it, or uninstall the older version first.")
                return
            try:
                self.install_dir = validate_install_location(self.location_edit.text(), self.required_bytes)
            except Exception as exc:
                QMessageBox.warning(self, "Installation location", str(exc))
                return
            self._set_page(2)
        elif index == 2:
            if not self.agree_checkbox.isChecked():
                return
            self._refresh_summary()
            self._set_page(3)
        elif index == 3:
            self._start_install()
        elif index == 5:
            self._finish_install(launch=self.launch_checkbox.isChecked())

    def _refresh_summary(self):
        self.install_dir = Path(self.location_edit.text().strip())
        free, _ = disk_space(self.install_dir)
        self.summary_location.setText(f"Installation location: {self.install_dir}")
        self.summary_required.setText(f"Required space: {format_bytes(self.required_bytes)}")
        self.summary_available.setText(f"Available space: {format_bytes(free)}")

    def _start_worker(self, mode: str, **kwargs):
        self.worker_thread = QThread(self)
        self.worker = Worker(mode, **kwargs)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_worker_done)
        self.worker.done.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self._on_thread_finished)
        self.worker_thread.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.start()

    def _on_thread_finished(self):
        self.worker_thread = None
        self.worker = None

    def _start_install(self):
        legacy = legacy_inno_install_path()
        selected = Path(self.location_edit.text().strip())
        if legacy and selected.resolve() != legacy.resolve():
            QMessageBox.warning(self, "Existing Clipi installation", f"An older Clipi installation was found at:\n{legacy}\n\nChoose that folder to upgrade it, or uninstall the older version first.")
            self._set_page(1)
            return
        try:
            self.install_dir = validate_install_location(self.location_edit.text(), self.required_bytes)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot install Clipi", str(exc))
            self._set_page(1)
            return
        if is_clipi_running():
            QMessageBox.warning(self, "Clipi is running", "Please save your work and close Clipi before installing or updating it.")
            return
        self._set_page(4)
        self.progress_bar.setValue(0)
        self.progress_status.setText("Preparing installation...")
        self.progress_path.setText(str(self.install_dir))
        self._start_worker(
            "install", payload_zip=self.payload_zip, uninstaller_exe=self.uninstaller_exe,
            install_dir=self.install_dir, create_desktop=False,
        )

    def _on_worker_done(self, success: bool, message: str, result):
        if self.worker_thread is not None:
            thread = self.worker_thread
            if thread.isRunning():
                thread.wait(3000)
            if not thread.isRunning():
                self.worker_thread = None
                self.worker = None
        if self.mode == "uninstall":
            if success:
                self._show_uninstall_complete()
            else:
                self._show_uninstall_error(message)
            return
        if success:
            self._set_page(5)
            self.footer_version.setText(f"Clipi v{APP_VERSION} • Installed successfully")
            self.primary_button.setText("Finish")
            self.primary_button.setEnabled(True)
            self.primary_button.clicked.disconnect()
            self.primary_button.clicked.connect(lambda: self._finish_install(launch=self.launch_checkbox.isChecked()))
            self.back_button.hide()
            self.cancel_button.hide()
            self.open_button = QPushButton("Open Clipi")
            self.open_button.setObjectName("primaryButton")
            self.open_button.clicked.connect(lambda: self._finish_install(launch=True))
            footer_layout = self.centralWidget().layout().itemAt(1).widget().layout().itemAt(2).widget().layout()
            footer_layout.insertWidget(footer_layout.count() - 1, self.open_button)
        else:
            QMessageBox.critical(self, "Installation failed", message)
            self._set_page(3)

    def cancel_action(self):
        if self.pages.currentIndex() == 4 and self.worker:
            self.worker.cancel()
            self.cancel_button.setEnabled(False)
            self.progress_status.setText("Cancelling safely...")
            return
        title = "Cancel Clipi Uninstaller" if self.mode == "uninstall" else "Cancel Clipi Setup"
        answer = QMessageBox.question(self, title, f"Are you sure you want to close {title.replace('Cancel ', '')}?")
        if answer == QMessageBox.StandardButton.Yes:
            self.close()

    def _finish_install(self, launch: bool):
        install_dir = self.install_dir
        if self.desktop_checkbox.isChecked():
            try:
                create_desktop_shortcut(install_dir)
            except Exception as exc:
                QMessageBox.warning(self, "Desktop shortcut", f"Clipi was installed, but the Desktop shortcut could not be created:\n{exc}")
        if launch:
            self._launch_clipi(install_dir)
        self.close()

    def _launch_clipi(self, install_dir: Path):
        exe = Path(install_dir) / "Clipi.exe"
        if not exe.is_file():
            QMessageBox.critical(None, "Clipi could not launch", f"The original Clipi application was not found:\n{exe}")
            return
        splash = SplashWindow()
        splash.show()
        app = QApplication.instance()
        if app is not None:
            app._clipi_splash = splash

        def close_splash():
            splash.close()
            if app is not None:
                app._clipi_splash = None

        def launch_original():
            ok, _pid = QProcess.startDetached(str(exe), [], str(install_dir))
            if not ok:
                close_splash()
                QMessageBox.critical(None, "Clipi could not launch", "Windows could not start Clipi. Please launch Clipi.exe from the installation folder.")
                return
            # The original Clipi process has started; let its own startup intro take over.
            QTimer.singleShot(450, close_splash)

        QTimer.singleShot(950, launch_original)

    def closeEvent(self, event):
        thread = self.worker_thread
        if thread is not None and thread.isRunning():
            if self.mode == "install" and self.pages.currentIndex() == 4:
                answer = QMessageBox.question(
                    self, "Cancel Clipi Setup",
                    "Installation is in progress. Do you want to cancel it safely?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer == QMessageBox.StandardButton.Yes and self.worker is not None:
                    self.worker.cancel()
                    self.progress_status.setText("Cancelling safely...")
                    self.cancel_button.setEnabled(False)
                event.ignore()
                return
            QMessageBox.information(self, "Please wait", "The current Clipi operation is still running. Please wait for it to finish.")
            event.ignore()
            return
        event.accept()

    # ---- Uninstaller flow -------------------------------------------------
    def _show_uninstall_welcome(self):
        self.setWindowTitle("Clipi Uninstaller")
        self.stepper.hide()
        self.pages.setCurrentWidget(self.welcome_page)
        # Replace the installer welcome content with a clear removal confirmation.
        page, layout = self._page_layout("Uninstall Clipi", "This will remove Clipi v1.6.2 and its installed application files from this computer.")
        layout.addWidget(make_card("▤", "Application files", "The Clipi program files and installed components will be removed."))
        layout.addWidget(make_card("⌂", "Your personal files are safe", "Your projects, exported videos, original media, settings, and personal data will be kept."))
        layout.addStretch(1)
        old = self.pages.widget(0)
        self.pages.removeWidget(old)
        old.deleteLater()
        self.welcome_page = page
        self.pages.insertWidget(0, page)
        self.pages.setCurrentIndex(0)
        self.primary_button.setText("Uninstall Clipi")
        self.primary_button.clicked.disconnect()
        self.primary_button.clicked.connect(self._start_uninstall)
        if not (self.install_dir / ".clipi_install_manifest.json").is_file():
            self.primary_button.setEnabled(False)
            self.footer_version.setText("No registered Clipi installation was found")
            layout.addWidget(make_label("No Clipi installation was found on this computer. Install Clipi first, then run this uninstaller.", "pageSubtitle"))
        self.back_button.hide()
        self.cancel_button.setText("Cancel")
        self.cancel_button.show()
        self.stepper.hide()

    def _start_uninstall(self):
        if is_clipi_running():
            QMessageBox.warning(self, "Clipi is still running", "Save your work and close Clipi, then select Uninstall again.")
            return
        answer = QMessageBox.question(
            self, "Confirm Uninstallation",
            "Are you sure you want to uninstall Clipi v1.6.2?\n\nYour projects, exported videos, settings, and personal files will be preserved.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._show_uninstall_progress()
        self._start_worker("uninstall", install_dir=self.install_dir)

    def _show_uninstall_progress(self):
        page, layout = self._page_layout("Uninstalling Clipi...", "Please wait while Clipi is being removed from your computer.")
        self.uninstall_progress = QProgressBar()
        self.uninstall_progress.setObjectName("installProgress")
        self.uninstall_progress.setRange(0, 100)
        self.uninstall_status = make_label("Preparing removal...")
        self.uninstall_status.setObjectName("progressStatus")
        layout.addSpacing(50)
        layout.addWidget(self.uninstall_progress)
        layout.addWidget(self.uninstall_status)
        layout.addStretch(1)
        self.pages.addWidget(page)
        self.pages.setCurrentWidget(page)
        self.primary_button.setEnabled(False)
        self.primary_button.setText("Uninstalling...")
        self.cancel_button.setEnabled(False)

    def _show_uninstall_complete(self):
        page, layout = self._page_layout("Clipi Uninstalled Successfully!", "Clipi has been removed from this computer.")
        success = make_label("✓")
        success.setObjectName("successMark")
        success.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(success)
        goodbye = make_label("Goodbye, my dear friend! If you ever need me again, just install me.\nI'll always be here for you.")
        goodbye.setAlignment(Qt.AlignmentFlag.AlignCenter)
        goodbye.setObjectName("pageSubtitle")
        layout.addWidget(goodbye)
        layout.addStretch(1)
        self.pages.addWidget(page)
        self.pages.setCurrentWidget(page)
        self.primary_button.setText("Finish")
        self.primary_button.setEnabled(True)
        self.primary_button.clicked.disconnect()
        self.primary_button.clicked.connect(self._finish_uninstall)
        self.cancel_button.hide()
        self.back_button.hide()
        self.stepper.hide()
        self.footer_version.setText("Clipi v1.6.2 • Uninstallation completed")

    def _finish_uninstall(self):
        install_dir = self.install_dir
        self._start_detached_cleanup(install_dir)
        self.close()

    @staticmethod
    def _schedule_uninstaller_delete_at_reboot(install_dir: Path) -> bool:
        """Last-resort cleanup if Windows prevents the detached helper from starting."""
        target = Path(install_dir) / "uninstaller.exe"
        if not target.exists():
            return True
        if os.name != "nt":
            return False
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
            kernel32.MoveFileExW.restype = wintypes.BOOL
            return bool(kernel32.MoveFileExW(str(target), None, 0x00000004))
        except Exception:
            return False

    def _start_detached_cleanup(self, install_dir: Path):
        if os.name != "nt":
            return
        try:
            source = resource_path("payload/clipi_cleanup.exe")
            if not source.is_file():
                raise FileNotFoundError("The Clipi cleanup helper is missing.")
            temp_exe = Path(tempfile.gettempdir()) / f"ClipiCleanup_{os.getpid()}_{int(time.time())}.exe"
            shutil.copy2(source, temp_exe)
            flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            subprocess.Popen(
                [str(temp_exe), str(install_dir), str(os.getpid()), str(temp_exe)],
                cwd=str(tempfile.gettempdir()), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=flags, close_fds=True,
            )
        except Exception as exc:
            # Preserve the requested Clipi folder, but make sure Windows has a
            # second chance to remove the installed uninstaller after reboot.
            if not self._schedule_uninstaller_delete_at_reboot(install_dir):
                QMessageBox.warning(
                    self, "Final cleanup needs attention",
                    "Clipi has been uninstalled, but Windows could not start the final cleanup helper. "
                    "The uninstaller file could not be scheduled for removal. "
                    f"Details: {exc}",
                )

    def _show_uninstall_error(self, message: str):
        QMessageBox.critical(self, "Uninstallation failed", message)
        self.primary_button.setText("Retry Uninstall")
        self.primary_button.setEnabled(True)
        self.primary_button.clicked.disconnect()
        self.primary_button.clicked.connect(self._start_uninstall)
        self.cancel_button.setEnabled(True)

    def _on_progress(self, value: int, message: str):
        if self.mode == "uninstall" and hasattr(self, "uninstall_progress"):
            self.uninstall_progress.setValue(value)
            self.uninstall_status.setText(message)
        else:
            self.progress_bar.setValue(value)
            self.progress_status.setText(message)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--uninstall", action="store_true")
    args, _ = parser.parse_known_args(argv)
    if os.name == "nt" and not is_admin():
        # PyInstaller's --uac-admin manifest normally elevates before this point.
        QMessageBox = None  # noqa: N816 - keep this path free of a Qt initialization.
        return 5
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Clipi Setup" if not args.uninstall else "Clipi Uninstaller")
    app.setApplicationVersion(APP_VERSION)
    icon = resource_path("assets/clipi.ico")
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    executable_name = Path(sys.executable).stem.lower()
    is_uninstaller = args.uninstall or executable_name in {"uninstaller", "clipi_uninstaller"}
    window = InstallerWindow("uninstall" if is_uninstaller else "install")
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
