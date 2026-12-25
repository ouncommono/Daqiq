# licensing/license_dialog.py
"""Persian RTL PySide6 Activation and License Management Dialog for Daqiq Desktop."""

import html
import os
from typing import Optional

from PySide6.QtCore import Qt, QTimer, QByteArray
from PySide6.QtGui import (
    QIcon,
    QFont,
    QDragEnterEvent,
    QDropEvent,
    QPixmap,
    QPainter,
    QPalette,
    QColor,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QPlainTextEdit,
    QFileDialog,
    QGroupBox,
    QFrame,
    QSizePolicy,
    QScrollArea,
    QWidget,
)

from .license_models import ValidationStatus, ValidationResult
from .license_verifier import get_status_message
from .license_policy import (
    LicenseService,
    FEATURE_LABELS_FA,
    get_active_features_fa,
    get_grace_mode_label_fa,
)


def _resolve_dialog_lang(explicit_lang: Optional[str] = None) -> str:
    raw = explicit_lang
    if not raw:
        try:
            from database import load_app_config
            cfg = load_app_config()
            raw = cfg.get("language") or cfg.get("app_language") or "fa"
        except Exception:
            raw = "fa"
    return "en" if str(raw or "fa").strip().lower() == "en" else "fa"


_LIC_TEXTS = {
    "fa": {
        "notice_default_title": "اعلان سیستم",
        "notice_default_hdr": "اعلان",
        "yes": "بله",
        "no": "خیر",
        "ok": "تأیید",
        "win_title": "سامانه مدیریت و فعال‌سازی لایسنس دقیق",
        "sub_title": "بررسی وضعیت اعتبار، دریافت شناسه دستگاه و فعال‌سازی نرم‌افزار",
        "status_box": "وضعیت لایسنس",
        "checking": "در حال بررسی وضعیت...",
        "step1_box": "گام ۱: دریافت فایل مشخصات سیستم",
        "step1_hint": "برای صدور یا تمدید لایسنس، فایل مشخصات سیستم (.daqreq) را ذخیره کرده و برای پشتیبانی ارسال کنید:",
        "copy_fp": "کپی شناسه",
        "copy_fp_tip": "کپی شناسه سخت‌افزاری سیستم",
        "copied": "کپی شد ✓",
        "export_req": "دریافت فایل مشخصات سیستم",
        "export_req_tip": "ایجاد و ذخیره فایل مشخصات سیستم (.daqreq)",
        "step2_box": "گام ۲: فعال‌سازی لایسنس",
        "step2_hint": "فایل لایسنس دریافتی (.daqlic) را انتخاب کنید، به داخل این پنجره بکشید، یا متن فعال‌سازی را وارد نمایید:",
        "import_file": "انتخاب فایل لایسنس (.daqlic)",
        "paste_token": "درج متن فعال‌سازی",
        "retry": "بررسی مجدد",
        "token_ph": "متن کد فعال‌سازی را در اینجا وارد نمایید...",
        "apply_token": "ثبت و فعال‌سازی",
        "details_box": "اطلاعات لایسنس فعال",
        "remove_lic": "حذف لایسنس",
        "remove_tip": "حذف لایسنس فعال از روی این سیستم",
        "enter_app": "ورود به برنامه",
        "exit_app": "خروج",
        "close": "بستن",
        "sec_id_prefix": "شناسه امنیتی برنامه",
        "sec_id_loading": "شناسه امنیتی برنامه: در حال بارگذاری...",
        "sec_id_tip": "برای کپی کردن شناسه امنیتی برنامه کلیک کنید",
        "sec_id_copied": "شناسه امنیتی برنامه کپی شد ✓",
        "light_mode": "☀️ حالت روشن",
        "dark_mode": "🌙 حالت تاریک",
        "hw_err": "خطا در دریافت شناسه سخت‌افزاری",
        "unknown": "نامشخص",
        "default_lbl": "پیش‌فرض",
        "valid_badge": "لایسنس معتبر و فعال است",
        "valid_desc": "تمامی بررسی‌های امنیتی و اعتبار لایسنس با موفقیت تأیید شدند.",
        "trial_badge": "نسخه آزمایشی فعال است",
        "missing_badge": "لایسنس فعال نیست",
        "missing_desc": "لایسنس فعالی روی این سیستم ثبت نشده است. برای فعال‌سازی، فایل لایسنس خود را بارگذاری کنید.",
        "expired_badge": "اعتبار لایسنس به پایان رسیده است",
        "expired_desc": "اعتبار این لایسنس به پایان رسیده است. لطفاً برای تمدید با پشتیبانی تماس بگیرید.",
        "clock_badge": "نیاز به همگام‌سازی ساعت سیستم",
        "clock_desc": "ساعت سیستم نیاز به تنظیم دارد. لطفاً ساعت و تاریخ ویندوز را تنظیم نمایید.",
        "invalid_badge": "لایسنس معتبر نیست",
        "invalid_desc": "فایل لایسنس معتبر نیست. لطفاً فایل صحیح را انتخاب کنید.",
        "must_valid_msg": "برای ورود به برنامه باید لایسنس معتبر و منقضی‌نشده فعال باشد.",
        "support_renew": "تماس با پشتیبانی جهت تمدید:",
        "support_get": "شماره پشتیبانی جهت دریافت یا تمدید لایسنس:",
        "holder": "نام دارنده",
        "lic_id": "شماره لایسنس",
        "sub_type": "نوع اشتراک",
        "expiry": "تاریخ انقضا",
        "max_dev": "دستگاه‌های مجاز",
        "dev_unit": "سیستم",
        "modules": "بخش‌های فعال",
        "unlimited": "نامحدود",
        "no_modules": "هیچ ماژولی فعال نیست",
        "req_save_ok_title": "ذخیره موفق",
        "req_save_err_title": "خطا در ذخیره فایل",
        "open_lic_title": "انتخاب فایل لایسنس دقیق",
        "act_ok_title": "فعال‌سازی موفق",
        "act_err_title": "خطا در فعال‌سازی",
        "exp_warn_title": "هشدار انقضای لایسنس",
        "grace_warn_title": "هشدار دوره ارفاق لایسنس",
        "del_confirm_title": "تأیید حذف لایسنس",
        "del_confirm_msg": "آیا از حذف لایسنس فعال از روی این سیستم اطمینان دارید؟\nپس از حذف، تا زمان ثبت لایسنس جدید، دسترسی به بخش‌های برنامه متوقف خواهد شد.",
        "del_done_title": "حذف لایسنس",
        "del_done_msg": "لایسنس با موفقیت از این سیستم حذف شد.",
        "days_left": "روز باقیمانده",
    },
    "en": {
        "notice_default_title": "System Notice",
        "notice_default_hdr": "Notice",
        "yes": "Yes",
        "no": "No",
        "ok": "OK",
        "win_title": "Daqiq License & Activation Manager",
        "sub_title": "Verify license validity, export hardware request, and activate the application",
        "status_box": "License Status",
        "checking": "Checking license status...",
        "step1_box": "Step 1: Export Hardware Request",
        "step1_hint": "Save the hardware specification file (.daqreq) and send it to support to issue or renew your license:",
        "copy_fp": "Copy ID",
        "copy_fp_tip": "Copy system hardware fingerprint",
        "copied": "Copied",
        "export_req": "Save Hardware Request (.daqreq)",
        "export_req_tip": "Create and save system hardware request (.daqreq)",
        "step2_box": "Step 2: Activate License",
        "step2_hint": "Select your license file (.daqlic), drag and drop it here, or paste the activation text:",
        "import_file": "Select License File (.daqlic)",
        "paste_token": "Paste Activation Text",
        "retry": "Recheck",
        "token_ph": "Paste activation token JSON/text here...",
        "apply_token": "Apply & Activate",
        "details_box": "Active License Details",
        "remove_lic": "Remove License",
        "remove_tip": "Remove the active license from this device",
        "enter_app": "Launch Application",
        "exit_app": "Exit",
        "close": "Close",
        "sec_id_prefix": "App Security ID",
        "sec_id_loading": "App Security ID: Loading...",
        "sec_id_tip": "Click to copy App Security ID",
        "sec_id_copied": "App Security ID Copied",
        "light_mode": "Light Mode",
        "dark_mode": "Dark Mode",
        "hw_err": "Failed to read hardware ID",
        "unknown": "Unknown",
        "default_lbl": "Default",
        "valid_badge": "License is Valid & Active",
        "valid_desc": "All security and license validity checks passed.",
        "trial_badge": "Trial License Active",
        "missing_badge": "No Active License",
        "missing_desc": "No active license was found on this system. Load a valid license file to activate.",
        "expired_badge": "License Has Expired",
        "expired_desc": "This license has expired. Please contact support to renew.",
        "clock_badge": "System Clock Sync Required",
        "clock_desc": "System clock rollback or skew detected. Please synchronize Windows date and time.",
        "invalid_badge": "Invalid License",
        "invalid_desc": "The license file is invalid. Please select a valid license.",
        "must_valid_msg": "A valid, non-expired license is required to launch the application.",
        "support_renew": "Contact support to renew:",
        "support_get": "Support phone for activation/renewal:",
        "holder": "License Holder",
        "lic_id": "License ID",
        "sub_type": "Subscription Type",
        "expiry": "Expires At",
        "max_dev": "Authorized Devices",
        "dev_unit": "device(s)",
        "modules": "Enabled Modules",
        "unlimited": "Unlimited",
        "no_modules": "No active modules",
        "req_save_ok_title": "Saved Successfully",
        "req_save_err_title": "File Save Error",
        "open_lic_title": "Select Daqiq License File",
        "act_ok_title": "Activation Successful",
        "act_err_title": "Activation Error",
        "exp_warn_title": "License Expired Warning",
        "grace_warn_title": "License Grace Period",
        "del_confirm_title": "Confirm License Removal",
        "del_confirm_msg": "Are you sure you want to remove the active license from this device?\nApplication access will pause until a new license is activated.",
        "del_done_title": "License Removed",
        "del_done_msg": "The license was removed from this system.",
        "days_left": "days remaining",
    },
}


def _lt(key: str, lang: str = "fa") -> str:
    lk = "en" if str(lang or "fa").lower() == "en" else "fa"
    return _LIC_TEXTS[lk].get(key, _LIC_TEXTS["fa"].get(key, key))


def _try_update_app_config_theme(is_dark: bool):
    """Safely persist theme preference to app_config.json if possible."""
    try:
        from database import load_app_config, save_app_config
        cfg = load_app_config()
        cfg["theme"] = "dark" if is_dark else "light"
        save_app_config(cfg)
    except Exception:
        pass


def _render_crisp_logo_pixmap(icon_path: Optional[str], target_px: int = 60, dpr: float = 2.0) -> Optional[QPixmap]:
    """Render crisp HiDPI-aware logo preferring vector SVG over raster PNG."""
    candidates = []
    if icon_path:
        base, ext = os.path.splitext(icon_path)
        svg_sibling = f"{base}.svg"
        if ext.lower() != ".svg" and os.path.isfile(svg_sibling):
            candidates.append(svg_sibling)
        candidates.append(icon_path)

    for cand in candidates:
        if not cand or not os.path.isfile(cand):
            continue
        if cand.lower().endswith(".svg"):
            try:
                from PySide6.QtSvg import QSvgRenderer
                with open(cand, "rb") as f:
                    svg_bytes = f.read()
                renderer = QSvgRenderer(QByteArray(svg_bytes))
                if renderer.isValid():
                    phys = max(1, int(round(target_px * max(1.0, dpr))))
                    pix = QPixmap(phys, phys)
                    pix.fill(Qt.transparent)
                    painter = QPainter(pix)
                    painter.setRenderHint(QPainter.Antialiasing, True)
                    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
                    renderer.render(painter)
                    painter.end()
                    pix.setDevicePixelRatio(max(1.0, dpr))
                    return pix
            except Exception:
                pass
        pix = QPixmap(cand)
        if not pix.isNull():
            phys = max(1, int(round(target_px * max(1.0, dpr))))
            scaled = pix.scaled(phys, phys, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(max(1.0, dpr))
            return scaled
    return None


def _build_light_palette() -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#f4f7fb"))
    pal.setColor(QPalette.WindowText, QColor("#0f172a"))
    pal.setColor(QPalette.Base, QColor("#ffffff"))
    pal.setColor(QPalette.AlternateBase, QColor("#f1f5f9"))
    pal.setColor(QPalette.Text, QColor("#0f172a"))
    pal.setColor(QPalette.Button, QColor("#e2e8f0"))
    pal.setColor(QPalette.ButtonText, QColor("#0f172a"))
    pal.setColor(QPalette.Highlight, QColor("#0284c7"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    return pal


def _build_dark_palette() -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#0b1220"))
    pal.setColor(QPalette.WindowText, QColor("#f8fafc"))
    pal.setColor(QPalette.Base, QColor("#111c30"))
    pal.setColor(QPalette.AlternateBase, QColor("#17253d"))
    pal.setColor(QPalette.Text, QColor("#f8fafc"))
    pal.setColor(QPalette.Button, QColor("#1e293b"))
    pal.setColor(QPalette.ButtonText, QColor("#f8fafc"))
    pal.setColor(QPalette.Highlight, QColor("#38bdf8"))
    pal.setColor(QPalette.HighlightedText, QColor("#0b1220"))
    return pal


class ThemedNoticeDialog(QDialog):
    """Self-contained theme-aware Persian RTL alert/confirmation dialog."""

    _KIND_META = {
        "info": ("ℹ", "#0284c7", "#e0f2fe", "#0c4a6e"),
        "success": ("✓", "#16a34a", "#dcfce7", "#064e3b"),
        "warning": ("!", "#d97706", "#fef3c7", "#451a03"),
        "error": ("✕", "#dc2626", "#fee2e2", "#450a0a"),
        "danger": ("✕", "#dc2626", "#fee2e2", "#450a0a"),
        "question": ("؟", "#0284c7", "#e0f2fe", "#0c4a6e"),
    }

    def __init__(
        self,
        parent=None,
        title: str = "",
        message: str = "",
        *,
        kind: str = "info",
        is_dark_theme: Optional[bool] = None,
        buttons: str = "ok",
        destructive: bool = False,
        details: str = "",
        lang: Optional[str] = None,
    ):
        super().__init__(parent)
        if is_dark_theme is None:
            is_dark_theme = bool(getattr(parent, "is_dark_theme", False))
        self.is_dark_theme = bool(is_dark_theme)
        self._lang = _resolve_dialog_lang(lang or getattr(parent, "_lang", None))
        is_en = (self._lang == "en")
        self.kind = kind if kind in self._KIND_META else "info"
        self.buttons_mode = buttons
        self.destructive = bool(destructive)
        self.result_button = "no" if buttons == "yes_no" else "ok"

        self.setObjectName("DaqiqNoticeDialogRoot")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setLayoutDirection(Qt.LeftToRight if is_en else Qt.RightToLeft)
        self.setModal(True)
        self.setWindowTitle(title or _lt("notice_default_title", self._lang))
        self.setMinimumWidth(420)
        self.setMaximumWidth(620)
        if parent is not None and hasattr(parent, "windowIcon") and not parent.windowIcon().isNull():
            self.setWindowIcon(parent.windowIcon())

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header card with icon badge + title
        self.header_card = QFrame()
        self.header_card.setObjectName("noticeBodyCard")
        card_layout = QVBoxLayout(self.header_card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        symbol, accent_hex, _, _ = self._KIND_META[self.kind]
        self.lbl_icon = QLabel(symbol)
        self.lbl_icon.setObjectName("noticeIconBadge")
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        self.lbl_icon.setFixedSize(40, 40)
        top_row.addWidget(self.lbl_icon, 0, Qt.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        self.lbl_title = QLabel(title or _lt("notice_default_hdr", self._lang))
        self.lbl_title.setObjectName("noticeTitleLabel")
        self.lbl_title.setAlignment((Qt.AlignLeft if is_en else Qt.AlignRight) | Qt.AlignVCenter)
        self.lbl_title.setWordWrap(True)
        text_col.addWidget(self.lbl_title)

        self.lbl_message = QLabel(message or "")
        self.lbl_message.setObjectName("noticeMessageLabel")
        self.lbl_message.setAlignment((Qt.AlignLeft if is_en else Qt.AlignRight) | Qt.AlignTop)
        self.lbl_message.setWordWrap(True)
        self.lbl_message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text_col.addWidget(self.lbl_message)

        top_row.addLayout(text_col, 1)
        card_layout.addLayout(top_row)

        if details:
            self.txt_details = QPlainTextEdit()
            self.txt_details.setObjectName("noticeDetailsEdit")
            self.txt_details.setReadOnly(True)
            self.txt_details.setLayoutDirection(Qt.LeftToRight)
            self.txt_details.setPlainText(details)
            self.txt_details.setFixedHeight(96)
            card_layout.addWidget(self.txt_details)
        else:
            self.txt_details = None

        root.addWidget(self.header_card)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch(1)

        self.btn_ok = None
        self.btn_yes = None
        self.btn_no = None
        self._action_buttons = []

        if self.buttons_mode == "yes_no":
            self.btn_yes = QPushButton(_lt("yes", self._lang))
            self.btn_yes.setObjectName("noticeDangerBtn" if self.destructive else "noticePrimaryBtn")
            self.btn_yes.setCursor(Qt.PointingHandCursor)
            self.btn_yes.clicked.connect(self._accept_yes)
            btn_row.addWidget(self.btn_yes)

            self.btn_no = QPushButton(_lt("no", self._lang))
            self.btn_no.setObjectName("noticeSecondaryBtn")
            self.btn_no.setCursor(Qt.PointingHandCursor)
            self.btn_no.setDefault(True)
            self.btn_no.clicked.connect(self._reject_no)
            btn_row.addWidget(self.btn_no)
            self._action_buttons = [self.btn_yes, self.btn_no]
        else:
            self.btn_ok = QPushButton(_lt("ok", self._lang))
            self.btn_ok.setObjectName("noticeDangerBtn" if self.kind in ("error", "danger") else "noticePrimaryBtn")
            self.btn_ok.setCursor(Qt.PointingHandCursor)
            self.btn_ok.setDefault(True)
            self.btn_ok.clicked.connect(self._accept_ok)
            btn_row.addWidget(self.btn_ok)
            self._action_buttons = [self.btn_ok]

        btn_row.addStretch(1)
        root.addLayout(btn_row)

        self._accent_hex = accent_hex
        self._apply_theme()

    def _accept_ok(self):
        self.result_button = "ok"
        self.accept()

    def _accept_yes(self):
        self.result_button = "yes"
        self.accept()

    def _reject_no(self):
        self.result_button = "no"
        self.reject()

    def buttons(self):
        """Return action QPushButtons for consistent dialog inspection."""
        return list(self._action_buttons)

    def _apply_theme(self):
        _, accent_hex, light_badge_bg, dark_badge_bg = self._KIND_META[self.kind]
        if self.is_dark_theme:
            pal = _build_dark_palette()
            bg = "#0b1220"
            card_bg = "#111c30"
            border = "#2a3b58"
            title_fg = "#f8fafc"
            msg_fg = "#e2e8f0"
            badge_bg = dark_badge_bg
            badge_fg = "#f8fafc"
            sec_bg = "#1e293b"
            sec_hover = "#334155"
            sec_fg = "#f8fafc"
            sec_border = "#64748b"
            input_bg = "#0f172a"
        else:
            pal = _build_light_palette()
            bg = "#f4f7fb"
            card_bg = "#ffffff"
            border = "#cbd5e1"
            title_fg = "#0f172a"
            msg_fg = "#1e293b"
            badge_bg = light_badge_bg
            badge_fg = accent_hex
            sec_bg = "#e2e8f0"
            sec_hover = "#cbd5e1"
            sec_fg = "#0f172a"
            sec_border = "#94a3b8"
            input_bg = "#f8fafc"

        self.setPalette(pal)
        qss = f"""
        QDialog#DaqiqNoticeDialogRoot {{
            background-color: {bg};
            color: {title_fg};
            font-family: "Tahoma", "Vazirmatn", "Segoe UI", sans-serif;
        }}
        #DaqiqNoticeDialogRoot QFrame#noticeBodyCard {{
            background-color: {card_bg};
            border: 1px solid {border};
            border-radius: 10px;
        }}
        #DaqiqNoticeDialogRoot QLabel#noticeIconBadge {{
            background-color: {badge_bg};
            color: {badge_fg};
            border: 2px solid {accent_hex};
            border-radius: 20px;
            font-size: 17px;
            font-weight: bold;
        }}
        #DaqiqNoticeDialogRoot QLabel#noticeTitleLabel {{
            background: transparent;
            color: {title_fg};
            font-size: 14px;
            font-weight: bold;
        }}
        #DaqiqNoticeDialogRoot QLabel#noticeMessageLabel {{
            background: transparent;
            color: {msg_fg};
            font-size: 12px;
            line-height: 1.45;
        }}
        #DaqiqNoticeDialogRoot QPlainTextEdit#noticeDetailsEdit {{
            background-color: {input_bg};
            color: {msg_fg};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 6px;
            font-family: "Consolas", "Courier New", monospace;
            font-size: 11px;
        }}
        #DaqiqNoticeDialogRoot QPushButton {{
            min-width: 96px;
            min-height: 32px;
            border-radius: 7px;
            padding: 6px 18px;
            font-size: 12px;
            font-weight: bold;
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticePrimaryBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(14,165,233,0.92), stop:1 rgba(2,132,199,0.98));
            color: #ffffff;
            border: 1px solid rgba(125,211,252,0.55);
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticePrimaryBtn:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0284c7, stop:1 #0369a1);
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticePrimaryBtn:pressed {{
            background-color: #075985;
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticeDangerBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(239,68,68,0.92), stop:1 rgba(220,38,38,0.98));
            color: #ffffff;
            border: 1px solid rgba(252,165,165,0.52);
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticeDangerBtn:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #dc2626, stop:1 #b91c1c);
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticeDangerBtn:pressed {{
            background-color: #991b1b;
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticeSecondaryBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {sec_bg}, stop:1 {sec_hover});
            color: {sec_fg};
            border: 1px solid {sec_border};
        }}
        #DaqiqNoticeDialogRoot QPushButton#noticeSecondaryBtn:hover {{
            background: {sec_hover};
        }}
        """
        self.setStyleSheet(qss)
        st = self.style()
        for w in [self] + self.findChildren(QWidget):
            try:
                st.unpolish(w)
                st.polish(w)
                w.update()
            except Exception:
                pass


class LicenseDialog(QDialog):
    """Persian RTL activation and license status dialog with 100% isolated Light/Dark theming."""

    def __init__(
        self,
        service: LicenseService,
        parent=None,
        icon_path: Optional[str] = None,
        is_dark_theme: bool = False,
        is_startup_gate: bool = True,
        lang: Optional[str] = None,
    ):
        super().__init__(parent)
        self.setObjectName("LicenseDialogRoot")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)

        self.service = service
        self.icon_path = icon_path
        self.is_dark_theme = bool(is_dark_theme)
        self.is_startup_gate = bool(is_startup_gate)
        self._lang = _resolve_dialog_lang(lang)
        is_en = (self._lang == "en")
        self.current_result: Optional[ValidationResult] = None
        self._current_key_fp_text: str = ""
        self._status_state: str = "missing"

        self._key_fp_revert_timer = QTimer(self)
        self._key_fp_revert_timer.setSingleShot(True)
        self._key_fp_revert_timer.timeout.connect(self._restore_key_fp_label)

        self._hw_fp_revert_timer = QTimer(self)
        self._hw_fp_revert_timer.setSingleShot(True)
        self._hw_fp_revert_timer.timeout.connect(self._restore_copy_fp_button)

        self.setWindowTitle(_lt("win_title", self._lang))
        self.setLayoutDirection(Qt.LeftToRight if is_en else Qt.RightToLeft)
        self.setFont(QFont("Segoe UI" if is_en else "Tahoma", 10))
        self.setMinimumSize(600, 560)
        self.resize(700, 660)
        self.setAcceptDrops(True)

        if self.icon_path and os.path.exists(self.icon_path):
            self.setWindowIcon(QIcon(self.icon_path))

        self._build_ui()
        self._apply_theme()
        self.refresh_status()

    def accept(self):
        """Enforce fail-closed startup gate: never accept unless license evaluates active/valid."""
        if self.is_startup_gate:
            try:
                res = self.service.check_license(force_reload=True)
            except Exception:
                res = None
            if not res or not res.is_valid:
                self.refresh_status()
                msg = (
                    _lt("must_valid_msg", self._lang)
                    if self._lang == "en"
                    else (res.message_fa if res and res.message_fa else _lt("must_valid_msg", self._lang))
                )
                self._show_notice(
                    _lt("invalid_badge", self._lang),
                    msg,
                    kind="warning",
                )
                return
        super().accept()

    def closeEvent(self, event):
        self._key_fp_revert_timer.stop()
        self._hw_fp_revert_timer.stop()
        super().closeEvent(event)

    def _build_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 12)
        main_layout.setSpacing(10)

        # Header section (symmetrical 3-column grid so title stays geometrically centered)
        self.header_frame = QFrame()
        self.header_frame.setObjectName("licHeaderFrame")
        self.header_frame.setFrameShape(QFrame.NoFrame)
        self.header_grid = QGridLayout(self.header_frame)
        self.header_grid.setContentsMargins(14, 12, 14, 12)
        self.header_grid.setHorizontalSpacing(12)
        self.header_grid.setVerticalSpacing(0)
        self.header_grid.setColumnStretch(0, 0)
        self.header_grid.setColumnStretch(1, 1)
        self.header_grid.setColumnStretch(2, 0)

        # Crisp HiDPI vector logo
        self.icon_lbl = QLabel()
        self.icon_lbl.setObjectName("licLogoLabel")
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.icon_lbl.setFixedSize(64, 64)
        dpr = max(1.0, float(self.devicePixelRatioF() or 2.0))
        logo_pix = _render_crisp_logo_pixmap(self.icon_path, target_px=58, dpr=dpr)
        if logo_pix is not None and not logo_pix.isNull():
            self.icon_lbl.setPixmap(logo_pix)
        self.header_grid.addWidget(self.icon_lbl, 0, 0, Qt.AlignLeading | Qt.AlignVCenter)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(4)
        self.title_lbl = QLabel(_lt("win_title", self._lang))
        self.title_lbl.setObjectName("licHeaderTitle")
        self.title_lbl.setAlignment(Qt.AlignCenter)
        self.sub_lbl = QLabel(_lt("sub_title", self._lang))
        self.sub_lbl.setObjectName("licHeaderSubtitle")
        self.sub_lbl.setAlignment(Qt.AlignCenter)
        self.sub_lbl.setWordWrap(True)
        title_vbox.addWidget(self.title_lbl)
        title_vbox.addWidget(self.sub_lbl)
        self.header_grid.addLayout(title_vbox, 0, 1)

        # Theme toggle button in header
        self.btn_theme_toggle = QPushButton()
        self.btn_theme_toggle.setObjectName("licThemeToggleBtn")
        self.btn_theme_toggle.setCursor(Qt.PointingHandCursor)
        self.btn_theme_toggle.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_theme_toggle.clicked.connect(self._toggle_theme)
        self.header_grid.addWidget(self.btn_theme_toggle, 0, 2, Qt.AlignTrailing | Qt.AlignVCenter)

        main_layout.addWidget(self.header_frame)
        self._sync_header_symmetry()

        # Scrollable container for middle contents
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("licScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        self.scroll_widget = QWidget()
        self.scroll_widget.setObjectName("licScrollContent")
        self.scroll_widget.setAttribute(Qt.WA_StyledBackground, True)
        self.scroll_widget.setAutoFillBackground(True)
        self.scroll_layout = QVBoxLayout(self.scroll_widget)
        self.scroll_layout.setContentsMargins(4, 4, 4, 4)
        self.scroll_layout.setSpacing(10)

        is_en = (self._lang == "en")
        lang_dir = Qt.LeftToRight if is_en else Qt.RightToLeft
        lang_align = Qt.AlignLeft if is_en else Qt.AlignRight
        dir_str = "ltr" if is_en else "rtl"
        align_str = "left" if is_en else "right"

        # Status Box
        self.status_box = QGroupBox(_lt("status_box", self._lang))
        self.status_box.setObjectName("licStatusBox")
        self.status_box.setAlignment(lang_align)
        sb_layout = QVBoxLayout(self.status_box)
        sb_layout.setSpacing(8)

        self.lbl_status_badge = QLabel(_lt("checking", self._lang))
        self.lbl_status_badge.setObjectName("licStatusBadge")
        self.lbl_status_badge.setLayoutDirection(lang_dir)
        self.lbl_status_badge.setAlignment(Qt.AlignCenter)
        sb_layout.addWidget(self.lbl_status_badge)

        self.lbl_status_desc = QLabel("")
        self.lbl_status_desc.setObjectName("licStatusDesc")
        self.lbl_status_desc.setWordWrap(True)
        self.lbl_status_desc.setLayoutDirection(lang_dir)
        self.lbl_status_desc.setAlignment(lang_align | Qt.AlignVCenter)
        sb_layout.addWidget(self.lbl_status_desc)

        self.scroll_layout.addWidget(self.status_box)

        # Step 1: Hardware Request Box
        self.step1_box = QGroupBox(_lt("step1_box", self._lang))
        self.step1_box.setObjectName("licStep1Box")
        self.step1_box.setAlignment(lang_align)
        step1_layout = QVBoxLayout(self.step1_box)
        step1_layout.setSpacing(8)

        self.step1_hint = QLabel(
            f'<div dir="{dir_str}" align="{align_str}">'
            f'{html.escape(_lt("step1_hint", self._lang))}'
            "</div>"
        )
        self.step1_hint.setObjectName("licHintLabel")
        self.step1_hint.setWordWrap(True)
        self.step1_hint.setTextFormat(Qt.RichText)
        self.step1_hint.setLayoutDirection(lang_dir)
        self.step1_hint.setAlignment(lang_align | Qt.AlignVCenter)
        step1_layout.addWidget(self.step1_hint)

        hw_row = QHBoxLayout()
        hw_row.setSpacing(8)
        self.ed_hw_fp = QLineEdit()
        self.ed_hw_fp.setObjectName("licHwFpEdit")
        self.ed_hw_fp.setReadOnly(True)
        self.ed_hw_fp.setLayoutDirection(Qt.LeftToRight)
        self.ed_hw_fp.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hw_row.addWidget(self.ed_hw_fp, 1)

        self.btn_copy_fp = QPushButton(_lt("copy_fp", self._lang))
        self.btn_copy_fp.setObjectName("licSecondaryBtn")
        self.btn_copy_fp.setCursor(Qt.PointingHandCursor)
        self.btn_copy_fp.setToolTip(_lt("copy_fp_tip", self._lang))
        self.btn_copy_fp.clicked.connect(self._copy_fingerprint)
        hw_row.addWidget(self.btn_copy_fp)

        self.btn_export_req = QPushButton(_lt("export_req", self._lang))
        self.btn_export_req.setObjectName("licTealBtn")
        self.btn_export_req.setCursor(Qt.PointingHandCursor)
        self.btn_export_req.setToolTip(_lt("export_req_tip", self._lang))
        self.btn_export_req.clicked.connect(self._export_request_flow)
        hw_row.addWidget(self.btn_export_req)

        step1_layout.addLayout(hw_row)
        self.scroll_layout.addWidget(self.step1_box)

        # Step 2: License Import Box
        self.step2_box = QGroupBox(_lt("step2_box", self._lang))
        self.step2_box.setObjectName("licStep2Box")
        self.step2_box.setAlignment(lang_align)
        step2_layout = QVBoxLayout(self.step2_box)
        step2_layout.setSpacing(8)

        self.step2_hint = QLabel(
            f'<div dir="{dir_str}" align="{align_str}">'
            f'{html.escape(_lt("step2_hint", self._lang))}'
            "</div>"
        )
        self.step2_hint.setObjectName("licHintLabel")
        self.step2_hint.setWordWrap(True)
        self.step2_hint.setTextFormat(Qt.RichText)
        self.step2_hint.setLayoutDirection(lang_dir)
        self.step2_hint.setAlignment(lang_align | Qt.AlignVCenter)
        step2_layout.addWidget(self.step2_hint)

        import_row = QHBoxLayout()
        import_row.setSpacing(8)
        self.btn_import_file = QPushButton(_lt("import_file", self._lang))
        self.btn_import_file.setObjectName("licPrimaryBtn")
        self.btn_import_file.setCursor(Qt.PointingHandCursor)
        self.btn_import_file.clicked.connect(self._import_license_file_flow)
        import_row.addWidget(self.btn_import_file)

        self.btn_paste_token = QPushButton(_lt("paste_token", self._lang))
        self.btn_paste_token.setObjectName("licSlateBtn")
        self.btn_paste_token.setCursor(Qt.PointingHandCursor)
        self.btn_paste_token.clicked.connect(self._toggle_token_box)
        import_row.addWidget(self.btn_paste_token)

        self.btn_retry = QPushButton(_lt("retry", self._lang))
        self.btn_retry.setObjectName("licSecondaryBtn")
        self.btn_retry.setCursor(Qt.PointingHandCursor)
        self.btn_retry.clicked.connect(self.refresh_status)
        import_row.addWidget(self.btn_retry)

        import_row.addStretch()
        step2_layout.addLayout(import_row)

        # Collapsible text token input
        self.token_frame = QFrame()
        self.token_frame.setObjectName("licTokenFrame")
        self.token_frame.setVisible(False)
        t_layout = QVBoxLayout(self.token_frame)
        t_layout.setContentsMargins(0, 6, 0, 2)
        t_layout.setSpacing(6)
        self.txt_token = QPlainTextEdit()
        self.txt_token.setObjectName("licTokenEdit")
        self.txt_token.setPlaceholderText(_lt("token_ph", self._lang))
        self.txt_token.setFixedHeight(68)
        t_layout.addWidget(self.txt_token)
        self.btn_apply_token = QPushButton(_lt("apply_token", self._lang))
        self.btn_apply_token.setObjectName("licPrimaryBtn")
        self.btn_apply_token.setCursor(Qt.PointingHandCursor)
        self.btn_apply_token.clicked.connect(self._apply_token_flow)
        t_layout.addWidget(self.btn_apply_token)
        step2_layout.addWidget(self.token_frame)

        self.scroll_layout.addWidget(self.step2_box)

        # License Details Area (Visible when valid)
        self.details_box = QGroupBox(_lt("details_box", self._lang))
        self.details_box.setObjectName("licDetailsBox")
        self.details_box.setAlignment(lang_align)
        dt_layout = QVBoxLayout(self.details_box)

        self.lbl_details = QLabel()
        self.lbl_details.setObjectName("licDetailsLabel")
        self.lbl_details.setWordWrap(True)
        self.lbl_details.setLayoutDirection(lang_dir)
        self.lbl_details.setAlignment(lang_align | Qt.AlignTop)
        dt_layout.addWidget(self.lbl_details)
        self.scroll_layout.addWidget(self.details_box)
        self.scroll_layout.addStretch(1)

        self.scroll_area.setWidget(self.scroll_widget)
        main_layout.addWidget(self.scroll_area, 1)

        # Action Buttons Footer
        self.footer_frame = QFrame()
        self.footer_frame.setObjectName("licFooterFrame")
        act_row = QHBoxLayout(self.footer_frame)
        act_row.setContentsMargins(0, 4, 0, 0)
        act_row.setSpacing(8)

        self.btn_remove = QPushButton(_lt("remove_lic", self._lang))
        self.btn_remove.setObjectName("licDangerBtn")
        self.btn_remove.setCursor(Qt.PointingHandCursor)
        self.btn_remove.setToolTip(_lt("remove_tip", self._lang))
        self.btn_remove.clicked.connect(self._remove_license_flow)
        act_row.addWidget(self.btn_remove)

        act_row.addStretch()

        # Startup gate buttons
        self.btn_enter = QPushButton(_lt("enter_app", self._lang))
        self.btn_enter.setObjectName("licSuccessBtn")
        self.btn_enter.setCursor(Qt.PointingHandCursor)
        self.btn_enter.clicked.connect(self.accept)
        act_row.addWidget(self.btn_enter)

        self.btn_exit = QPushButton(_lt("exit_app", self._lang))
        self.btn_exit.setObjectName("licSlateBtn")
        self.btn_exit.setCursor(Qt.PointingHandCursor)
        self.btn_exit.clicked.connect(self.reject)
        act_row.addWidget(self.btn_exit)

        # In-app close button
        self.btn_close = QPushButton(_lt("close", self._lang))
        self.btn_close.setObjectName("licPrimaryBtn")
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self.accept)
        act_row.addWidget(self.btn_close)

        main_layout.addWidget(self.footer_frame)

        # Clickable Security Key ID Footer (exact label: شناسه امنیتی برنامه / App Security ID)
        self.lbl_key_fp = QLabel(_lt("sec_id_loading", self._lang))
        self.lbl_key_fp.setObjectName("licKeyFpFooter")
        self.lbl_key_fp.setAlignment(Qt.AlignCenter)
        self.lbl_key_fp.setCursor(Qt.PointingHandCursor)
        self.lbl_key_fp.setToolTip(_lt("sec_id_tip", self._lang))
        self.lbl_key_fp.mousePressEvent = self._copy_key_fingerprint
        main_layout.addWidget(self.lbl_key_fp)

    def _sync_header_symmetry(self):
        """Match left and right header column widths so title remains centered."""
        if not hasattr(self, "header_grid"):
            return
        toggle_w = int(self.btn_theme_toggle.sizeHint().width() or 0)
        icon_w = int(self.icon_lbl.width() or 64)
        side_w = max(icon_w, toggle_w, 132)
        self.header_grid.setColumnMinimumWidth(0, side_w)
        self.header_grid.setColumnMinimumWidth(2, side_w)

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_header_symmetry()

    def _toggle_theme(self):
        """Toggle between Dark and Light mode and apply immediately."""
        self.is_dark_theme = not self.is_dark_theme
        _try_update_app_config_theme(self.is_dark_theme)
        self._apply_theme()

    def _style_status_badge(self):
        """Style status badge cleanly for current theme and validation state."""
        state = getattr(self, "_status_state", "missing")
        if self.is_dark_theme:
            palette_map = {
                "valid": ("#064e3b", "#6ee7b7", "#10b981"),
                "grace": ("#451a03", "#fcd34d", "#f59e0b"),
                "trial": ("#1e1b4b", "#a5b4fc", "#6366f1"),
                "invalid": ("#450a0a", "#fca5a5", "#ef4444"),
            }
        else:
            palette_map = {
                "valid": ("#dcfce7", "#15803d", "#86efac"),
                "grace": ("#fef3c7", "#b45309", "#fcd34d"),
                "trial": ("#e0e7ff", "#3730a3", "#a5b4fc"),
                "invalid": ("#fee2e2", "#b91c1c", "#fca5a5"),
            }
        bg, fg, border = palette_map.get(state, palette_map["invalid"])
        self.lbl_status_badge.setStyleSheet(
            f"#LicenseDialogRoot QLabel#licStatusBadge {{ "
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            f"font-size: 13px; font-weight: bold; padding: 9px 12px; border-radius: 8px; }}"
        )

    def _apply_theme(self):
        """Apply 100% self-contained Light or Dark styling isolated from parent QApplication QSS."""
        if self.is_dark_theme:
            pal = _build_dark_palette()
            bg = "#0b1220"
            card_bg = "#111c30"
            input_bg = "#17253d"
            border = "#2a3b58"
            text = "#f8fafc"
            sub_text = "#cbd5e1"
            muted = "#94a3b8"
            group_title = "#38bdf8"
            header_grad = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0f172a, stop:1 #1e3a8a)"
            header_border = "#334155"
            sec_bg = "#1e293b"
            sec_hover = "#334155"
            sec_fg = "#f8fafc"
            sec_border = "#475569"
            danger_bg = "#991b1b"
            danger_hover = "#b91c1c"
            danger_fg = "#fef2f2"
            danger_border = "#f87171"
            scroll_track = "#111c30"
            scroll_handle = "#334155"
            self.btn_theme_toggle.setText(_lt("light_mode", self._lang))
        else:
            pal = _build_light_palette()
            bg = "#f4f7fb"
            card_bg = "#ffffff"
            input_bg = "#f8fafc"
            border = "#cbd5e1"
            text = "#0f172a"
            sub_text = "#334155"
            muted = "#475569"
            group_title = "#0369a1"
            header_grad = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1e3a8a, stop:1 #0284c7)"
            header_border = "#0284c7"
            sec_bg = "#f1f5f9"
            sec_hover = "#e2e8f0"
            sec_fg = "#0f172a"
            sec_border = "#cbd5e1"
            danger_bg = "#fee2e2"
            danger_hover = "#fecaca"
            danger_fg = "#991b1b"
            danger_border = "#ef4444"
            scroll_track = "#e2e8f0"
            scroll_handle = "#94a3b8"
            self.btn_theme_toggle.setText(_lt("dark_mode", self._lang))

        # Reset QPalette across root and scroll viewport so parent Dark QPalette never bleeds into Light mode
        for target in (self, self.scroll_area, self.scroll_area.viewport(), self.scroll_widget):
            target.setPalette(pal)

        qss = f"""
        QDialog#LicenseDialogRoot {{
            background-color: {bg};
            color: {text};
        }}
        #LicenseDialogRoot QWidget,
        #LicenseDialogRoot QWidget#licScrollContent {{
            background-color: {bg};
            color: {text};
        }}
        #LicenseDialogRoot QScrollArea#licScrollArea {{
            background-color: {bg};
            border: none;
        }}
        #LicenseDialogRoot QFrame#licHeaderFrame {{
            background: {header_grad};
            border: 1px solid {header_border};
            border-radius: 10px;
        }}
        #LicenseDialogRoot QLabel#licLogoLabel {{
            background: transparent;
            border: none;
        }}
        #LicenseDialogRoot QLabel#licHeaderTitle {{
            background: transparent;
            color: #ffffff;
            font-size: 15px;
            font-weight: bold;
        }}
        #LicenseDialogRoot QLabel#licHeaderSubtitle {{
            background: transparent;
            color: #e2e8f0;
            font-size: 11px;
        }}
        #LicenseDialogRoot QFrame#licFooterFrame,
        #LicenseDialogRoot QFrame#licTokenFrame {{
            background: transparent;
            border: none;
        }}
        #LicenseDialogRoot QGroupBox {{
            background-color: {card_bg};
            color: {group_title};
            border: 1px solid {border};
            border-radius: 9px;
            margin-top: 10px;
            padding: 14px 12px 12px 12px;
            font-weight: bold;
        }}
        #LicenseDialogRoot QGroupBox::title {{
            subcontrol-origin: margin;
            subcontrol-position: {'top left' if self._lang == 'en' else 'top right'};
            padding: 0 8px;
            color: {group_title};
            background-color: {card_bg};
        }}
        #LicenseDialogRoot QLabel {{
            background: transparent;
            color: {text};
        }}
        #LicenseDialogRoot QLabel#licHintLabel {{
            color: {sub_text};
            font-size: 11px;
            font-weight: normal;
        }}
        #LicenseDialogRoot QLabel#licStatusDesc {{
            color: {text};
            font-size: 11.5px;
            font-weight: normal;
            padding: 4px 2px;
        }}
        #LicenseDialogRoot QLabel#licDetailsLabel {{
            color: {text};
            font-size: 11px;
            font-weight: normal;
            line-height: 1.7;
        }}
        #LicenseDialogRoot QLabel#licKeyFpFooter {{
            color: {muted};
            font-size: 11px;
            font-family: Consolas, monospace;
            padding: 4px 6px;
        }}
        #LicenseDialogRoot QLineEdit,
        #LicenseDialogRoot QPlainTextEdit {{
            background-color: {input_bg};
            color: {text};
            border: 1px solid {border};
            border-radius: 6px;
            padding: 6px 8px;
            selection-background-color: #0284c7;
            selection-color: #ffffff;
        }}
        #LicenseDialogRoot QLineEdit#licHwFpEdit {{
            font-family: Consolas, monospace;
            font-size: 11px;
        }}
        #LicenseDialogRoot QPlainTextEdit#licTokenEdit {{
            font-family: Consolas, monospace;
            font-size: 10px;
        }}
        #LicenseDialogRoot QPushButton {{
            border-radius: 6px;
            padding: 7px 14px;
            font-weight: bold;
            border: 1px solid transparent;
        }}
        #LicenseDialogRoot QPushButton#licThemeToggleBtn {{
            background-color: rgba(255, 255, 255, 0.16);
            color: #ffffff;
            border: 1px solid rgba(255, 255, 255, 0.35);
            padding: 6px 12px;
        }}
        #LicenseDialogRoot QPushButton#licThemeToggleBtn:hover {{
            background-color: rgba(255, 255, 255, 0.28);
        }}
        #LicenseDialogRoot QPushButton#licPrimaryBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(14,165,233,0.92), stop:1 rgba(2,132,199,0.98));
            color: #ffffff;
            border: 1px solid rgba(125,211,252,0.52);
        }}
        #LicenseDialogRoot QPushButton#licPrimaryBtn:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0284c7, stop:1 #0369a1);
        }}
        #LicenseDialogRoot QPushButton#licTealBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(20,184,166,0.92), stop:1 rgba(13,148,136,0.98));
            color: #ffffff;
            border: 1px solid rgba(94,234,212,0.52);
        }}
        #LicenseDialogRoot QPushButton#licTealBtn:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0d9488, stop:1 #0f766e);
        }}
        #LicenseDialogRoot QPushButton#licSuccessBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(34,197,94,0.92), stop:1 rgba(22,163,74,0.98));
            color: #ffffff;
            border: 1px solid rgba(134,239,172,0.52);
            font-size: 12px;
            padding: 7px 20px;
        }}
        #LicenseDialogRoot QPushButton#licSuccessBtn:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #16a34a, stop:1 #15803d);
        }}
        #LicenseDialogRoot QPushButton#licSlateBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(100,116,139,0.92), stop:1 rgba(71,85,105,0.98));
            color: #ffffff;
            border: 1px solid rgba(148,163,184,0.50);
        }}
        #LicenseDialogRoot QPushButton#licSlateBtn:hover {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #475569, stop:1 #334155);
        }}
        #LicenseDialogRoot QPushButton#licSecondaryBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {sec_bg}, stop:1 {sec_hover});
            color: {sec_fg};
            border: 1px solid {sec_border};
        }}
        #LicenseDialogRoot QPushButton#licSecondaryBtn:hover {{
            background: {sec_hover};
        }}
        #LicenseDialogRoot QPushButton#licDangerBtn {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(239,68,68,0.22), stop:1 {danger_bg});
            color: {danger_fg};
            border: 1px solid {danger_border};
        }}
        #LicenseDialogRoot QPushButton#licDangerBtn:hover {{
            background: {danger_hover};
        }}
        #LicenseDialogRoot QScrollBar:vertical {{
            width: 10px;
            background: {scroll_track};
            border-radius: 5px;
            margin: 0px;
        }}
        #LicenseDialogRoot QScrollBar::handle:vertical {{
            min-height: 28px;
            background: {scroll_handle};
            border-radius: 5px;
        }}
        #LicenseDialogRoot QScrollBar::add-line:vertical,
        #LicenseDialogRoot QScrollBar::sub-line:vertical {{
            height: 0px;
            border: none;
            background: transparent;
        }}
        """
        self.setStyleSheet(qss)
        self._style_status_badge()
        self._sync_header_symmetry()

        # Force Qt style re-polish across the dialog tree to eliminate any parent QSS cache bleed
        st = self.style()
        for w in [self, self.scroll_area, self.scroll_area.viewport(), self.scroll_widget] + self.findChildren(QWidget):
            try:
                st.unpolish(w)
                st.polish(w)
                w.update()
            except Exception:
                pass

    def _toggle_token_box(self):
        self.token_frame.setVisible(not self.token_frame.isVisible())

    def dragEnterEvent(self, event: QDragEnterEvent):
        """Accept dropped files with .daqlic extension."""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                p = url.toLocalFile().lower()
                if p.endswith((".daqlic", ".lic", ".json")):
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent):
        """Process dropped license file."""
        for url in event.mimeData().urls():
            file_path = url.toLocalFile()
            if os.path.isfile(file_path) and file_path.lower().endswith((".daqlic", ".lic", ".json")):
                self._import_from_path(file_path)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _restore_key_fp_label(self):
        fp_str = self._current_key_fp_text or _lt("default_lbl", self._lang)
        self.lbl_key_fp.setText(f"{_lt('sec_id_prefix', self._lang)}: {fp_str}")

    def _copy_key_fingerprint(self, event=None):
        """Copy active security ID to clipboard with safe auto-revert timer."""
        raw_fp = getattr(self, "_current_key_fp_text", "")
        if raw_fp:
            app = QApplication.instance()
            if app:
                app.clipboard().setText(raw_fp)
                self._key_fp_revert_timer.stop()
                self.lbl_key_fp.setText(_lt("sec_id_copied", self._lang))
                self._key_fp_revert_timer.start(2500)

    def _restore_copy_fp_button(self):
        self.btn_copy_fp.setText(_lt("copy_fp", self._lang))

    def refresh_status(self):
        """Re-evaluate licensing state and update dialog controls."""
        is_en = (self._lang == "en")
        dir_str = "ltr" if is_en else "rtl"
        align_str = "left" if is_en else "right"
        try:
            fp = self.service.get_hardware_fingerprint()
            self.ed_hw_fp.setText(fp)
        except Exception:
            self.ed_hw_fp.setText(_lt("hw_err", self._lang))

        res = self.service.check_license(force_reload=True)
        self.current_result = res

        sec_id = None
        getter = getattr(self.service, "get_app_security_id_display", None)
        if callable(getter):
            cand = getter()
            if isinstance(cand, str) and cand.strip():
                sec_id = cand
        if sec_id:
            self._current_key_fp_text = sec_id
        else:
            fps = self.service.get_active_key_fingerprints()
            if fps:
                first_fp = fps[0]
                if isinstance(first_fp, dict):
                    self._current_key_fp_text = str(
                        first_fp.get("display") or first_fp.get("fingerprint") or _lt("unknown", self._lang)
                    )
                else:
                    self._current_key_fp_text = str(first_fp)
            else:
                self._current_key_fp_text = _lt("unknown", self._lang)
        key_fp_str = self._current_key_fp_text
        self._key_fp_revert_timer.stop()
        self._restore_key_fp_label()

        # Configure action buttons based on is_startup_gate and validity
        if self.is_startup_gate:
            self.btn_close.setVisible(False)
            self.btn_exit.setVisible(True)
        else:
            self.btn_enter.setVisible(False)
            self.btn_exit.setVisible(False)
            self.btn_close.setVisible(True)

        if res.is_valid and res.license:
            payload = res.license.payload
            lic_type_map = (
                {
                    "perpetual": "Perpetual (Lifetime)",
                    "subscription": "Timed Subscription",
                    "timed": "Timed",
                    "trial": "Trial",
                }
                if is_en
                else {
                    "perpetual": "دائمی (مادام‌العمر)",
                    "subscription": "اشتراکی زمان‌دار",
                    "timed": "مدت‌دار",
                    "trial": "آزمایشی",
                }
            )
            lic_type_disp = lic_type_map.get(payload.license_type, payload.license_type)

            expiry_text = _lt("unlimited", self._lang)
            if payload.expires_at:
                try:
                    import jdatetime
                    from .license_verifier import parse_iso8601_utc
                    dt = parse_iso8601_utc(payload.expires_at, end_of_day_if_date_only=True)
                    if is_en:
                        expiry_text = dt.strftime("%Y-%m-%d %H:%M UTC")
                    else:
                        jdt = jdatetime.datetime.fromgregorian(datetime=dt)
                        expiry_text = f"{jdt.strftime('%Y/%m/%d %H:%M')} (میلادی: {dt.strftime('%Y-%m-%d')})"
                except Exception:
                    expiry_text = payload.expires_at

            active_modules = get_active_features_fa(payload.features)
            if is_en:
                try:
                    from utils import i18n as _i18n
                    active_modules = [_i18n.translate_ui_text(m, "en") for m in active_modules]
                except Exception:
                    pass
                modules_str = ", ".join(active_modules) if active_modules else _lt("no_modules", self._lang)
            else:
                modules_str = "، ".join(active_modules) if active_modules else _lt("no_modules", self._lang)
            support_phone = ""
            try:
                support_phone = str(self.service.get_support_phone() or "").strip()
            except Exception:
                support_phone = ""

            if res.in_grace_period:
                self._status_state = "grace"
                if is_en:
                    mode_lbl = "Full" if str(res.grace_mode or "").lower() == "full" else "Read-Only"
                    rem_grace = f"{res.grace_days_remaining} days left" if res.grace_days_remaining is not None else "Active"
                    self.lbl_status_badge.setText(f"License Grace Period ({rem_grace} - {mode_lbl})")
                    mode_hint = (
                        "Reports, backups, and Excel exports remain active; creating or editing new data is paused until renewal."
                        if res.grace_mode == "readonly"
                        else "Full application access remains active during the grace period. Please renew before it ends."
                    )
                    desc_html = f'<div dir="ltr" align="left">Your license has expired and is in a temporary grace period ({html.escape(rem_grace)}, {html.escape(mode_lbl)} mode). {html.escape(mode_hint)}'
                else:
                    mode_fa = get_grace_mode_label_fa(res.grace_mode)
                    rem_grace = (
                        f"{res.grace_days_remaining} روز باقیمانده"
                        if res.grace_days_remaining is not None
                        else "فعال"
                    )
                    self.lbl_status_badge.setText(f"دوره مهلت لایسنس ({rem_grace} • {mode_fa})")
                    mode_hint = (
                        "امکان مشاهده گزارش‌ها، پشتیبان‌گیری و دریافت خروجی اکسل فعال است؛ ثبت یا ویرایش داده جدید تا زمان تمدید محدود شده است."
                        if res.grace_mode == "readonly"
                        else "دسترسی کامل نرم‌افزار در طول دوره مهلت فعال است؛ لطفاً پیش از اتمام مهلت نسبت به تمدید اقدام فرمایید."
                    )
                    desc_html = (
                        f'<div dir="rtl" align="right">'
                        f"لایسنس شما به پایان رسیده است و هم‌اکنون در دوره مهلت موقت قرار دارید ({html.escape(rem_grace)}، حالت {html.escape(mode_fa)}). "
                        f"{html.escape(mode_hint)}"
                    )
                if support_phone:
                    desc_html += (
                        f'<br><b>{html.escape(_lt("support_renew", self._lang))}</b> '
                        f'<span dir="ltr">{html.escape(support_phone)}</span>'
                    )
                desc_html += "</div>"
                self.lbl_status_desc.setText(desc_html)
            elif res.is_trial:
                self._status_state = "trial"
                rem = f" ({res.days_remaining} {_lt('days_left', self._lang)})" if res.days_remaining is not None else ""
                self.lbl_status_badge.setText(f"{_lt('trial_badge', self._lang)}{rem}")
                desc_text = _lt("valid_desc", self._lang) if is_en else (res.message_fa or _lt("valid_desc", self._lang))
                self.lbl_status_desc.setText(
                    f'<div dir="{dir_str}" align="{align_str}">{html.escape(desc_text)}</div>'
                )
            else:
                self._status_state = "valid"
                self.lbl_status_badge.setText(_lt("valid_badge", self._lang))
                desc_text = _lt("valid_desc", self._lang) if is_en else (res.message_fa or _lt("valid_desc", self._lang))
                self.lbl_status_desc.setText(
                    f'<div dir="{dir_str}" align="{align_str}">{html.escape(desc_text)}</div>'
                )

            info_text = (
                f'<div dir="{dir_str}" align="{align_str}">'
                f"<b>{html.escape(_lt('holder', self._lang))}:</b> {html.escape(str(payload.customer.name))}<br>"
                f"<b>{html.escape(_lt('lic_id', self._lang))}:</b> {html.escape(str(payload.license_id))}<br>"
                f"<b>{html.escape(_lt('sub_type', self._lang))}:</b> {html.escape(str(lic_type_disp))}<br>"
                f"<b>{html.escape(_lt('expiry', self._lang))}:</b> {html.escape(str(expiry_text))}<br>"
                f"<b>{html.escape(_lt('max_dev', self._lang))}:</b> {payload.max_devices} {html.escape(_lt('dev_unit', self._lang))}<br>"
                f"<b>{html.escape(_lt('modules', self._lang))}:</b> {html.escape(modules_str)}<br>"
                f"<b>{html.escape(_lt('sec_id_prefix', self._lang))}:</b> <code>{html.escape(key_fp_str)}</code>"
                "</div>"
            )
            self.lbl_details.setText(info_text)
            self.details_box.setVisible(True)
            if self.is_startup_gate:
                self.btn_enter.setVisible(True)
                self.btn_enter.setEnabled(True)
            self.btn_remove.setVisible(True)
        else:
            self._status_state = "invalid"
            support_phone = ""
            try:
                support_phone = str(self.service.get_support_phone() or "").strip()
            except Exception:
                support_phone = ""

            if res.status == ValidationStatus.MISSING:
                self.lbl_status_badge.setText(_lt("missing_badge", self._lang))
                friendly_msg = _lt("missing_desc", self._lang)
            elif res.status == ValidationStatus.EXPIRED:
                self.lbl_status_badge.setText(_lt("expired_badge", self._lang))
                friendly_msg = _lt("expired_desc", self._lang) if is_en else (res.message_fa or _lt("expired_desc", self._lang))
            elif res.status in (ValidationStatus.CLOCK_ROLLBACK, ValidationStatus.CLOCK_TAMPERED):
                self.lbl_status_badge.setText(_lt("clock_badge", self._lang))
                friendly_msg = _lt("clock_desc", self._lang) if is_en else (res.message_fa or _lt("clock_desc", self._lang))
            else:
                self.lbl_status_badge.setText(_lt("invalid_badge", self._lang))
                if is_en:
                    detailed_en = get_status_message(res.status, "en")
                    friendly_msg = f"{detailed_en or _lt('invalid_desc', 'en')} ({res.status.value})"
                else:
                    friendly_msg = res.message_fa or _lt("invalid_desc", self._lang)

            desc_html = f'<div dir="{dir_str}" align="{align_str}">{html.escape(friendly_msg)}'
            if support_phone and res.status in (
                ValidationStatus.MISSING,
                ValidationStatus.EXPIRED,
                ValidationStatus.CLOCK_ROLLBACK,
                ValidationStatus.CLOCK_TAMPERED,
                ValidationStatus.UNAUTHORIZED_DEVICE,
                ValidationStatus.HARDWARE_MISMATCH,
                ValidationStatus.INVALID_SIGNATURE,
                ValidationStatus.CORRUPTED_LICENSE,
            ):
                desc_html += (
                    f'<br><b>{html.escape(_lt("support_get", self._lang))}</b> '
                    f'<span dir="ltr">{html.escape(support_phone)}</span>'
                )
            desc_html += "</div>"
            self.lbl_status_desc.setText(desc_html)
            self.details_box.setVisible(False)
            if self.is_startup_gate:
                self.btn_enter.setVisible(False)
                self.btn_enter.setEnabled(False)
            self.btn_remove.setVisible(False)

        self._style_status_badge()

    def _copy_fingerprint(self):
        """Copy the hardware fingerprint to system clipboard."""
        fp = self.ed_hw_fp.text().strip()
        if fp and not fp.startswith("خطا") and not fp.startswith("Failed"):
            app = QApplication.instance()
            if app:
                app.clipboard().setText(fp)
                self._hw_fp_revert_timer.stop()
                self.btn_copy_fp.setText(_lt("copied", self._lang))
                self._hw_fp_revert_timer.start(2500)

    def _show_notice(
        self,
        title: str,
        message: str,
        *,
        kind: str = "info",
        buttons: str = "ok",
        destructive: bool = False,
    ) -> int:
        dlg = ThemedNoticeDialog(
            parent=self,
            title=title,
            message=message,
            kind=kind,
            is_dark_theme=self.is_dark_theme,
            buttons=buttons,
            destructive=destructive,
            lang=self._lang,
        )
        return dlg.exec()

    def _export_request_flow(self):
        """Prompt user to save .daqreq hardware request file."""
        path, _ = QFileDialog.getSaveFileName(
            self,
            _lt("export_req", self._lang),
            "Daqiq_Hardware_Request.daqreq",
            "Daqiq Request (*.daqreq);;JSON Files (*.json);;All Files (*)",
        )
        if not path:
            return
        try:
            self.service.export_device_request_file(path)
            ok_msg = (
                f"Hardware request saved successfully:\n{path}\n\nPlease send this file to support."
                if self._lang == "en"
                else f"فایل مشخصات سیستم با موفقیت ذخیره شد:\n{path}\n\nلطفاً این فایل را برای پشتیبانی ارسال فرمایید."
            )
            self._show_notice(_lt("req_save_ok_title", self._lang), ok_msg, kind="success")
        except Exception as e:
            err_msg = (
                f"Unable to save hardware request file:\n{e}"
                if self._lang == "en"
                else f"امکان ذخیره فایل مشخصات سیستم وجود ندارد:\n{e}"
            )
            self._show_notice(_lt("req_save_err_title", self._lang), err_msg, kind="error")

    def _import_license_file_flow(self):
        """Prompt user to select a .daqlic file."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            _lt("open_lic_title", self._lang),
            "",
            "Daqiq License (*.daqlic *.lic);;JSON Files (*.json);;All Files (*)",
        )
        if path:
            self._import_from_path(path)

    def _show_import_result_notice(self, res, invalid_fallback: str, success_msg: str):
        is_en = (self._lang == "en")
        if res.status == ValidationStatus.EXPIRED:
            msg = _lt("expired_desc", "en") if is_en else (res.message_fa or "این لایسنس معتبر است اما مهلت اعتبار آن به پایان رسیده است؛ محدودیت‌های دسترسی اعمال شد.")
            self._show_notice(_lt("exp_warn_title", self._lang), msg, kind="warning")
            return True
        if res.is_valid and res.in_grace_period:
            if is_en:
                mode_lbl = "Read-Only" if str(res.grace_mode or "").lower() == "readonly" else "Temporary Full"
                msg = f"License registered in grace period ({mode_lbl}). Please contact support to renew."
            else:
                mode_fa = "فقط‌خواندنی (Read-Only)" if str(res.grace_mode or "").lower() == "readonly" else "کامل موقت"
                msg = f"لایسنس ثبت شد اما در دوره ارفاق ({mode_fa}) قرار دارد. لطفاً برای تمدید اقدام کنید."
            self._show_notice(_lt("grace_warn_title", self._lang), msg, kind="warning")
            return True
        if res.is_valid:
            self._show_notice(_lt("act_ok_title", self._lang), success_msg, kind="success")
            return True
        if is_en:
            detailed_en = get_status_message(res.status, "en")
            msg = detailed_en or invalid_fallback
        else:
            msg = res.message_fa or invalid_fallback
        self._show_notice(_lt("act_err_title", self._lang), msg, kind="warning")
        return False

    def _import_from_path(self, path: str):
        res = self.service.import_license_file(path)
        self._show_import_result_notice(
            res,
            "The selected license file is invalid." if self._lang == "en" else "فایل لایسنس انتخاب‌شده معتبر نیست.",
            "License verified and activated successfully on this system." if self._lang == "en" else "لایسنس با موفقیت بررسی و بر روی این سیستم فعال شد.",
        )
        self.refresh_status()

    def _apply_token_flow(self):
        token = self.txt_token.toPlainText().strip()
        if not token:
            return
        res = self.service.import_license_token(token)
        if self._show_import_result_notice(
            res,
            "The entered activation code is invalid." if self._lang == "en" else "کد واردشده معتبر نیست.",
            "License verified and registered successfully." if self._lang == "en" else "لایسنس با موفقیت بررسی و ثبت شد.",
        ):
            self.txt_token.clear()
            self.token_frame.setVisible(False)
        self.refresh_status()

    def _remove_license_flow(self):
        """Remove active license after user confirmation."""
        confirm = self._show_notice(
            _lt("del_confirm_title", self._lang),
            _lt("del_confirm_msg", self._lang),
            kind="question",
            buttons="yes_no",
            destructive=True,
        )
        if confirm == QDialog.Accepted:
            self.service.remove_license()
            self._show_notice(
                _lt("del_done_title", self._lang),
                _lt("del_done_msg", self._lang),
                kind="info",
            )
            self.refresh_status()
