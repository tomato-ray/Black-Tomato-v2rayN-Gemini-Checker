"""
Modern Redesigned PyQt6 Desktop GUI for Black Tomato (v2rayN-Gemini-Checker) v1.5.1.
- Black Tomato brand identity & crisp multi-DPI window/taskbar icon.
- Direct live node switching via velocore REST API (double-click, inspector button, context menu, Fast Recommend).
- Auto-launches v2rayN.exe minimized in background on boot/startup when offline.
- Modern card-based neutral UI, smooth partition tabs, US state filter, local favorites & usage counter,
  fresh reset-on-refresh, and high-speed single-wave streaming engine.
"""
import asyncio
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QBrush, QColor, QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .detector import GeminiRegionDetector
from .exporter import export_csv, export_json, export_passed_names
from .models import (
    AppSettings,
    CheckResult,
    CheckStatus,
    DETECT_MODE_LABELS,
    DetectMode,
    NodeInfo,
    NodeUsage,
    STATUS_STYLE,
)
from .purity_checker import IPPurityChecker, PurityResult
from .storage import AppStorage, is_portable_mode
from .v2rayn_controller import (
    LiveProxyState,
    get_live_status,
    hide_v2rayn_window,
    launch_v2rayn_background,
    show_v2rayn_window,
    switch_live_node,
)
from .v2rayn_reader import (
    auto_detect_v2rayn_dir,
    is_us_node,
    load_nodes_from_v2rayn,
    validate_v2rayn_dir,
)


def resolve_asset(filename: str) -> Optional[Path]:
    candidates = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "assets" / filename)
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "assets" / filename)
        candidates.append(exe_dir / "_internal" / "assets" / filename)
    else:
        candidates.append(Path(__file__).resolve().parent.parent / "assets" / filename)
    for p in candidates:
        if p.is_file():
            return p
    return None


APP_QSS = """
QMainWindow, QDialog {
    background-color: #F3F5F8;
    color: #181A1F;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E4E8EE;
    border-radius: 10px;
}
QLabel {
    color: #1F242D;
}
QPushButton {
    background-color: #FFFFFF;
    color: #1F242D;
    border: 1px solid #D5DCE6;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #B4C0D0;
}
QPushButton:pressed {
    background-color: #EDF1F7;
}
QPushButton:disabled {
    background-color: #F5F7FA;
    color: #9AA5B4;
    border-color: #E5E9F0;
}
QPushButton#PrimaryAccent {
    background-color: #D9480F;
    color: #FFFFFF;
    border: 1px solid #C2410C;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#PrimaryAccent:hover {
    background-color: #C2410C;
}
QPushButton#PrimaryAccent:disabled {
    background-color: #FDBA74;
    border-color: #FDBA74;
    color: #FFFFFF;
}
QPushButton#ObsidianBtn {
    background-color: #181A1F;
    color: #FFFFFF;
    border: 1px solid #181A1F;
    font-weight: 600;
    padding: 5px 11px;
}
QPushButton#ObsidianBtn:hover {
    background-color: #2D313B;
}
QPushButton#ObsidianBtn:disabled {
    background-color: #9CA3AF;
    border-color: #9CA3AF;
}
QPushButton#DangerBtn {
    background-color: #DC2626;
    color: #FFFFFF;
    border: 1px solid #B91C1C;
    font-weight: 600;
    padding: 5px 10px;
}
QPushButton#DangerBtn:hover {
    background-color: #B91C1C;
}
QPushButton#DangerBtn:disabled {
    background-color: #F5F7FA;
    color: #B0B8C5;
    border-color: #E5E9F0;
}
QPushButton#TabPill {
    background-color: #F3F5F8;
    color: #4B5563;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 10px;
    font-weight: 500;
}
QPushButton#TabPill:hover {
    background-color: #E7ECF2;
    color: #111827;
}
QPushButton#TabPill:checked {
    background-color: #181A1F;
    color: #FFFFFF;
    font-weight: 600;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    color: #181A1F;
    border: 1px solid #D5DCE6;
    border-radius: 7px;
    padding: 5px 9px;
    min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #181A1F;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #FAFBFD;
    border: none;
    gridline-color: #F1F4F8;
    selection-background-color: #EBF1FF;
    selection-color: #111827;
    outline: 0;
}
QTableWidget::item {
    padding: 2px 6px;
    border-bottom: 1px solid #F1F4F8;
}
QTableWidget::item:selected {
    background-color: #EBF1FF;
    color: #111827;
}
QHeaderView::section {
    background-color: #F8FAFC;
    color: #475569;
    font-weight: 600;
    font-size: 12px;
    padding: 6px 6px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    border-right: 1px solid #F1F5F9;
}
QHeaderView::section:hover {
    background-color: #EEF2F7;
    color: #111827;
}
QTextEdit {
    background-color: #FAFBFD;
    color: #1F2937;
    border: 1px solid #E5E9F0;
    border-radius: 7px;
    padding: 6px;
}
QProgressBar {
    background-color: #E5E9F0;
    border: none;
    border-radius: 6px;
    min-height: 22px;
    text-align: center;
    color: #1F242D;
    font-weight: 600;
    font-size: 12px;
}
QProgressBar::chunk {
    background-color: #181A1F;
    border-radius: 6px;
}
QGroupBox {
    font-weight: 600;
    color: #1F242D;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 10px;
    background-color: #FFFFFF;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #D8DEE8;
    border-radius: 8px;
    padding: 5px;
}
QMenu::item {
    padding: 6px 18px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: #F1F5F9;
    color: #111827;
}
QStatusBar {
    background-color: #F3F5F8;
    color: #64748B;
    font-size: 12px;
}
"""


class SortableTableItem(QTableWidgetItem):
    def __init__(self, text: str, sort_key=None) -> None:
        super().__init__(text)
        self._sort_key = sort_key if sort_key is not None else text.lower()

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, SortableTableItem):
            try:
                return self._sort_key < other._sort_key
            except TypeError:
                return str(self._sort_key) < str(other._sort_key)
        return super().__lt__(other)


class LaunchV2RayNThread(QThread):
    finished_signal = pyqtSignal(bool, str, object)  # ok, msg, LiveProxyState

    def __init__(self, v2rayn_dir: str, hide_window: bool = True) -> None:
        super().__init__()
        self.v2rayn_dir = v2rayn_dir
        self.hide_window = hide_window

    def run(self) -> None:
        ok, msg, state = launch_v2rayn_background(self.v2rayn_dir, wait_timeout=12.0, hide_window=self.hide_window)
        self.finished_signal.emit(ok, msg, state)


class PurityWorkerThread(QThread):
    node_started = pyqtSignal(str)
    node_finished = pyqtSignal(object, int, int)  # PurityResult, done, total
    batch_finished = pyqtSignal(bool)
    error_occurred = pyqtSignal(str)

    def __init__(self, nodes: List[NodeInfo], settings: AppSettings) -> None:
        super().__init__()
        self.nodes = nodes
        self.settings = settings
        self._checker = IPPurityChecker(settings)

    def cancel(self) -> None:
        self._checker.cancel()

    def run(self) -> None:
        try:
            asyncio.run(
                self._checker.check_many_purity(
                    self.nodes,
                    on_start=lambda name: self.node_started.emit(name),
                    on_result=lambda res, d, t: self.node_finished.emit(res, d, t),
                )
            )
            self.batch_finished.emit(self._checker.is_cancelled)
        except Exception as e:
            self.error_occurred.emit(f"IP 纯净度测试异常: {e}")
            self.batch_finished.emit(True)


class CheckWorkerThread(QThread):
    node_started = pyqtSignal(str)
    node_finished = pyqtSignal(object, int, int)
    batch_finished = pyqtSignal(bool)
    error_occurred = pyqtSignal(str)

    def __init__(self, nodes: List[NodeInfo], settings: AppSettings, api_key: Optional[str] = None) -> None:
        super().__init__()
        self.nodes = nodes
        self.settings = settings
        self.api_key = api_key
        self._detector = GeminiRegionDetector(settings, api_key=api_key)

    def cancel(self) -> None:
        self._detector.cancel()

    def run(self) -> None:
        try:
            asyncio.run(
                self._detector.check_many(
                    self.nodes,
                    on_start=lambda name: self.node_started.emit(name),
                    on_result=lambda res, d, t: self.node_finished.emit(res, d, t),
                )
            )
            self.batch_finished.emit(self._detector.is_cancelled)
        except Exception as e:
            self.error_occurred.emit(f"批量检测异常: {e}")
            self.batch_finished.emit(True)


class RecommendWorkerThread(QThread):
    tier_started = pyqtSignal(str, int)
    node_started = pyqtSignal(str)
    node_finished = pyqtSignal(object, int, int)
    recommend_finished = pyqtSignal(object, object, bool)
    error_occurred = pyqtSignal(str)

    def __init__(
        self,
        tiers: List[Tuple[str, List[NodeInfo]]],
        settings: AppSettings,
        exclude_names: Set[str],
        api_key: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.tiers = tiers
        self.settings = settings
        self.exclude_names = set(exclude_names)
        self.api_key = api_key
        self._detector = GeminiRegionDetector(settings, api_key=api_key)
        self._user_cancelled = False

    def cancel(self) -> None:
        self._user_cancelled = True
        self._detector.cancel()

    def run(self) -> None:
        try:
            tier_name, winner = asyncio.run(
                self._detector.fast_recommend(
                    self.tiers,
                    exclude_names=self.exclude_names,
                    on_tier=lambda tname, cnt: self.tier_started.emit(tname, cnt),
                    on_start=lambda name: self.node_started.emit(name),
                    on_result=lambda res, d, t: self.node_finished.emit(res, d, t),
                )
            )
            self.recommend_finished.emit(tier_name, winner, self._user_cancelled)
        except Exception as e:
            self.error_occurred.emit(f"快速推荐异常: {e}")
            self.recommend_finished.emit(None, None, True)


class RecommendResultDialog(QDialog):
    ACTION_CONNECT = 1
    ACTION_NEXT = 2
    ACTION_CLOSE = 0

    def __init__(self, tier_name: str, res: CheckResult, node: Optional[NodeInfo], proxy_online: bool, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("⚡ 快速推荐结果")
        self.setMinimumWidth(500)
        self.action_taken = self.ACTION_CLOSE

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel(f"推荐可用节点：{res.node}")
        title.setStyleSheet("font-size: 17px; font-weight: 700; color: #146C2E;")
        layout.addWidget(title)

        badge = QLabel(f"{tier_name}   ·   检测耗时 {res.elapsed_ms} ms")
        badge.setStyleSheet("color: #475569; font-weight: 600;")
        layout.addWidget(badge)

        delay_txt = f"{node.v2rayn_delay_ms} ms" if (node and node.v2rayn_delay_ms is not None) else "-"
        info = QTextEdit()
        info.setReadOnly(True)
        info.setMaximumHeight(150)
        info.setFont(QFont("Consolas", 9))
        info.setPlainText(
            "\n".join(
                [
                    f"Google 识别地区 : {res.google_region or '-'}",
                    f"细分地区(州/市) : {res.sub_region_label or '-'}",
                    f"运营商 / 组织   : {res.ip_org or '-'}",
                    f"实测出口 IP     : {res.exit_ip or '-'}",
                    f"v2rayN 原延迟   : {delay_txt}",
                    f"服务差异说明    : {res.surface_note or '-'}",
                ]
            )
        )
        layout.addWidget(info)

        btn_row = QHBoxLayout()
        btn_connect = QPushButton("立即连接此节点 (+1)" if proxy_online else "复制节点名并记为使用 (+1)")
        btn_connect.setObjectName("ObsidianBtn")
        btn_connect.clicked.connect(self._on_connect)

        btn_next = QPushButton("换一个推荐")
        btn_next.setObjectName("PrimaryAccent")
        btn_next.clicked.connect(self._on_next)

        btn_close = QPushButton("关闭")
        btn_close.clicked.connect(self.reject)

        btn_row.addWidget(btn_connect)
        btn_row.addWidget(btn_next)
        btn_row.addStretch()
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

    def _on_connect(self) -> None:
        self.action_taken = self.ACTION_CONNECT
        self.accept()

    def _on_next(self) -> None:
        self.action_taken = self.ACTION_NEXT
        self.accept()


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, storage: AppStorage, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(560)
        self._settings = AppSettings.from_dict(settings.to_dict())
        self._storage = storage

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        grp_path = QGroupBox("v2rayN 目录与后台联动")
        v_path = QVBoxLayout(grp_path)
        f_path = QHBoxLayout()
        self.ed_dir = QLineEdit(self._settings.v2rayn_dir)
        btn_auto = QPushButton("自动检测")
        btn_auto.clicked.connect(self._auto_detect_dir)
        btn_browse = QPushButton("浏览...")
        btn_browse.clicked.connect(self._browse_dir)
        f_path.addWidget(self.ed_dir)
        f_path.addWidget(btn_auto)
        f_path.addWidget(btn_browse)
        v_path.addLayout(f_path)

        self.chk_autolaunch = QCheckBox("启动本工具时，若 v2rayN 未运行则自动在后台静默拉起（开机只需打开本工具）")
        self.chk_autolaunch.setChecked(self._settings.auto_launch_v2rayn)
        v_path.addWidget(self.chk_autolaunch)

        self.chk_autohide = QCheckBox("启动本工具时自动隐藏 v2rayN 任务栏窗口（使其静默在托盘后台运行）")
        self.chk_autohide.setChecked(self._settings.auto_hide_v2rayn_window)
        v_path.addWidget(self.chk_autohide)
        layout.addWidget(grp_path)

        grp_params = QGroupBox("性能与检测参数")
        form = QFormLayout(grp_params)

        self.cb_mode = QComboBox()
        for mode_val, label in DETECT_MODE_LABELS.items():
            self.cb_mode.addItem(label, mode_val)
        idx = self.cb_mode.findData(self._settings.detect_mode)
        if idx >= 0:
            self.cb_mode.setCurrentIndex(idx)
        form.addRow("检测方式：", self.cb_mode)

        self.sp_timeout = QDoubleSpinBox()
        self.sp_timeout.setRange(3.0, 60.0)
        self.sp_timeout.setSingleStep(1.0)
        self.sp_timeout.setSuffix(" 秒")
        self.sp_timeout.setValue(self._settings.timeout_seconds)
        form.addRow("请求超时时间：", self.sp_timeout)

        self.sp_concurrency = QSpinBox()
        self.sp_concurrency.setRange(1, 30)
        self.sp_concurrency.setValue(self._settings.max_concurrency)
        form.addRow("最大并发数量：", self.sp_concurrency)

        self.sp_retries = QSpinBox()
        self.sp_retries.setRange(0, 5)
        self.sp_retries.setValue(self._settings.retry_count)
        form.addRow("失败重试次数：", self.sp_retries)

        self.sp_jitter = QSpinBox()
        self.sp_jitter.setRange(0, 1000)
        self.sp_jitter.setSingleStep(10)
        self.sp_jitter.setSuffix(" ms")
        self.sp_jitter.setValue(self._settings.request_jitter_ms)
        form.addRow("请求防风控抖动：", self.sp_jitter)

        self.chk_dedup = QCheckBox("启用同出口 IP 抢占去重（提速并防风控）")
        self.chk_dedup.setChecked(self._settings.dedup_exit_ip)
        form.addRow("", self.chk_dedup)

        self.chk_restore = QCheckBox("启动时恢复上次检测缓存（默认关闭：每次打开与刷新均重置为「未测试」）")
        self.chk_restore.setChecked(self._settings.restore_last_results_on_startup)
        form.addRow("", self.chk_restore)
        layout.addWidget(grp_params)

        grp_api = QGroupBox("可选：Gemini API Key 安全配置（Windows DPAPI 加密）")
        v_api = QVBoxLayout(grp_api)
        self.lbl_key_state = QLabel()
        self._refresh_key_state()
        v_api.addWidget(self.lbl_key_state)

        h_key = QHBoxLayout()
        self.ed_api_key = QLineEdit()
        self.ed_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_api_key.setPlaceholderText("留空保持不变；输入 Key 后点击加密保存")
        btn_save_key = QPushButton("加密保存")
        btn_save_key.clicked.connect(self._save_key)
        btn_del_key = QPushButton("清除")
        btn_del_key.clicked.connect(self._delete_key)
        h_key.addWidget(self.ed_api_key)
        h_key.addWidget(btn_save_key)
        h_key.addWidget(btn_del_key)
        v_api.addLayout(h_key)
        layout.addWidget(grp_api)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _refresh_key_state(self) -> None:
        if self._storage.has_api_key():
            self.lbl_key_state.setText("已安全保存 API Key（DPAPI 加密）")
            self.lbl_key_state.setStyleSheet("color: #146C2E; font-weight: 600;")
        else:
            self.lbl_key_state.setText("未配置 API Key（默认免认证双源模式无需配置）")
            self.lbl_key_state.setStyleSheet("color: #64748B;")

    def _auto_detect_dir(self) -> None:
        detected = auto_detect_v2rayn_dir()
        if detected:
            self.ed_dir.setText(detected)
            QMessageBox.information(self, "自动检测成功", f"已定位本机 v2rayN 目录：\n{detected}")
        else:
            QMessageBox.warning(self, "未自动找到", "未能自动定位 v2rayN 目录，请点击「浏览...」手动选择。")

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "选择 v2rayN 目录", self.ed_dir.text())
        if chosen:
            self.ed_dir.setText(chosen)

    def _save_key(self) -> None:
        raw = self.ed_api_key.text().strip()
        if not raw:
            return
        try:
            self._storage.save_api_key(raw)
            self.ed_api_key.clear()
            self._refresh_key_state()
            QMessageBox.information(self, "已保存", "API Key 已通过 Windows DPAPI 加密保存。")
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))

    def _delete_key(self) -> None:
        self._storage.delete_api_key()
        self.ed_api_key.clear()
        self._refresh_key_state()

    def _on_accept(self) -> None:
        ok, msg = validate_v2rayn_dir(self.ed_dir.text().strip())
        if not ok:
            QMessageBox.warning(self, "目录校验失败", msg)
            return
        self._settings.v2rayn_dir = self.ed_dir.text().strip()
        self._settings.auto_launch_v2rayn = self.chk_autolaunch.isChecked()
        self._settings.auto_hide_v2rayn_window = self.chk_autohide.isChecked()
        self._settings.detect_mode = self.cb_mode.currentData()
        self._settings.timeout_seconds = float(self.sp_timeout.value())
        self._settings.max_concurrency = int(self.sp_concurrency.value())
        self._settings.retry_count = int(self.sp_retries.value())
        self._settings.request_jitter_ms = int(self.sp_jitter.value())
        self._settings.dedup_exit_ip = self.chk_dedup.isChecked()
        self._settings.restore_last_results_on_startup = self.chk_restore.isChecked()
        self.accept()

    def get_settings(self) -> AppSettings:
        return self._settings


class MainWindow(QMainWindow):
    COL_NODE = 0
    COL_GROUP = 1
    COL_USAGE = 2
    COL_DELAY = 3
    COL_STATUS = 4
    COL_GREG = 5
    COL_SUBREG = 6
    COL_PURITY = 7
    COL_EXITIP = 8
    COL_ELAPSED = 9
    COL_SUMMARY = 10

    HEADERS = [
        "节点名称",
        "分组",
        "常用",
        "延迟",
        "Gemini 准入",
        "Google 地区",
        "美国州 / 细分地区",
        "IP 纯净度",
        "出口 IP",
        "耗时",
        "摘要",
    ]

    TAB_ALL = "ALL"
    TAB_FAV = "FAV"
    TAB_US = "US"
    TAB_OTHER = "OTHER"

    def __init__(self, storage: Optional[AppStorage] = None) -> None:
        super().__init__()
        self.storage = storage or AppStorage()
        self.settings = self.storage.load_settings()
        self.usage: Dict[str, NodeUsage] = self.storage.load_usage()
        self.nodes: List[NodeInfo] = []
        self.nodes_by_name: Dict[str, NodeInfo] = {}
        self.results: Dict[str, CheckResult] = {}
        self.active_tab: str = self.TAB_ALL
        self.worker: Optional[QThread] = None
        self._launch_thread: Optional[LaunchV2RayNThread] = None
        self._recommend_excludes: Set[str] = set()
        self._live_state: LiveProxyState = LiveProxyState()
        self._last_seen_live_node: Optional[str] = None

        self.setWindowTitle(f"Black Tomato (v2rayN-Gemini-Checker) v{__version__}")
        self.resize(1240, 760)
        self._apply_window_icon()
        self._init_ui()
        self._load_nodes(reset_results=not self.settings.restore_last_results_on_startup, is_startup=True)
        self._refresh_live_connection_status(auto_launch_if_offline=self.settings.auto_launch_v2rayn)

        # Lightweight live poll every 3s against local velocore REST API (<2ms)
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(3000)
        self._live_timer.timeout.connect(lambda: self._refresh_live_connection_status(auto_launch_if_offline=False))
        self._live_timer.start()

    def _apply_window_icon(self) -> None:
        ico = resolve_asset("black_tomato.ico") or resolve_asset("black_tomato.png")
        if ico:
            self.setWindowIcon(QIcon(str(ico)))

    def _init_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 6)
        root.setSpacing(6)

        # ============================================================
        # Card 1: Header Brand + Live v2rayN Connection Pill + Actions
        # ============================================================
        header_card = QFrame()
        header_card.setObjectName("Card")
        h_lay = QHBoxLayout(header_card)
        h_lay.setContentsMargins(10, 7, 10, 7)
        h_lay.setSpacing(8)

        # Brand Logo (Black Tomato)
        lbl_logo = QLabel()
        png_path = resolve_asset("black_tomato.png")
        if png_path:
            pix = QPixmap(str(png_path)).scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            lbl_logo.setPixmap(pix)
        else:
            lbl_logo.setText("●")
        h_lay.addWidget(lbl_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        lbl_title = QLabel("Black Tomato")
        lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #111827;")
        lbl_sub = QLabel("v2rayN Gemini 检测 · 热切换")
        lbl_sub.setStyleSheet("font-size: 11px; color: #64748B;")
        title_col.addWidget(lbl_title)
        title_col.addWidget(lbl_sub)
        h_lay.addLayout(title_col)

        h_lay.addSpacing(4)

        # Live v2rayN Connection Status Pill (clickable menu for hide/show v2rayN window)
        self.btn_live_pill = QPushButton("○ 正在检查 v2rayN 状态... ▾")
        self.btn_live_pill.setStyleSheet(
            "QPushButton { background-color: #F1F5F9; color: #475569; border: 1px solid #E2E8F0; "
            "border-radius: 14px; padding: 5px 12px; font-weight: 600; font-size: 12px; } "
            "QPushButton::menu-indicator { image: none; }"
        )
        pill_menu = QMenu(self)
        act_hide_v2 = QAction("隐藏 v2rayN 窗口到后台/托盘", self)
        act_hide_v2.triggered.connect(self._hide_v2rayn_now)
        act_show_v2 = QAction("显示 v2rayN 原窗口", self)
        act_show_v2.triggered.connect(self._show_v2rayn_now)
        act_boot_v2 = QAction("拉起 v2rayN 后台运行", self)
        act_boot_v2.triggered.connect(lambda: self._manual_launch_v2rayn(silent_auto=False))
        pill_menu.addAction(act_hide_v2)
        pill_menu.addAction(act_show_v2)
        pill_menu.addSeparator()
        pill_menu.addAction(act_boot_v2)
        self.btn_live_pill.setMenu(pill_menu)
        h_lay.addWidget(self.btn_live_pill)

        self.btn_start_v2 = QPushButton("启动 v2rayN 后台")
        self.btn_start_v2.setObjectName("ObsidianBtn")
        self.btn_start_v2.setVisible(False)
        self.btn_start_v2.clicked.connect(lambda: self._manual_launch_v2rayn(silent_auto=False))
        h_lay.addWidget(self.btn_start_v2)

        h_lay.addStretch()

        # Primary & Secondary Action Buttons
        self.btn_recommend = QPushButton("⚡ 快速推荐")
        self.btn_recommend.setObjectName("PrimaryAccent")
        self.btn_recommend.setToolTip("按「常用 → 美国 → 其他」顺序并发检测，找到首个可用节点立刻停止并支持一键直连")
        self.btn_recommend.clicked.connect(lambda: self._start_fast_recommend(reset_excludes=True))

        self.btn_test_fav = QPushButton("测常用 (0)")
        self.btn_test_fav.clicked.connect(self._test_favorite_nodes)

        self.btn_test_us = QPushButton("测美国 (0)")
        self.btn_test_us.setObjectName("ObsidianBtn")
        self.btn_test_us.clicked.connect(self._test_us_nodes)

        self.btn_test_all = QPushButton("测全部")
        self.btn_test_all.clicked.connect(self._test_all_nodes)

        self.btn_cancel = QPushButton("停止")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_test)

        self.btn_refresh = QPushButton("刷新重置")
        self.btn_refresh.setToolTip("重新加载最新节点列表并将检测状态重置为「未测试」（保留常用节点记录）")
        self.btn_refresh.clicked.connect(lambda: self._load_nodes(reset_results=True, is_startup=False))

        self.btn_export = QPushButton("导出 ▾")
        export_menu = QMenu(self)
        act_csv = QAction("导出当前视图 (CSV / Excel)", self)
        act_csv.triggered.connect(lambda: self._export("csv"))
        act_json = QAction("导出完整诊断数据 (JSON)", self)
        act_json.triggered.connect(lambda: self._export("json"))
        act_txt = QAction("仅导出「准入通过」节点名 (TXT)", self)
        act_txt.triggered.connect(lambda: self._export("passed"))
        export_menu.addAction(act_csv)
        export_menu.addAction(act_json)
        export_menu.addSeparator()
        export_menu.addAction(act_txt)
        self.btn_export.setMenu(export_menu)

        self.btn_settings = QPushButton("设置")
        self.btn_settings.clicked.connect(self._open_settings)

        for w in [
            self.btn_recommend, self.btn_test_us, self.btn_test_fav, self.btn_test_all,
            self.btn_cancel, self.btn_refresh, self.btn_export, self.btn_settings,
        ]:
            h_lay.addWidget(w)

        root.addWidget(header_card)

        # ============================================================
        # Card 2: Partition Tabs + Filters + Summary Pills
        # ============================================================
        flt_card = QFrame()
        flt_card.setObjectName("Card")
        flt = QHBoxLayout(flt_card)
        flt.setContentsMargins(10, 6, 10, 6)
        flt.setSpacing(6)

        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_buttons: Dict[str, QPushButton] = {}
        for key, label in [
            (self.TAB_ALL, "全部节点"),
            (self.TAB_FAV, "★ 常用节点"),
            (self.TAB_US, "仅美国节点"),
            (self.TAB_OTHER, "其他地区"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("TabPill")
            btn.setCheckable(True)
            btn.clicked.connect(lambda checked, k=key: self._switch_tab(k))
            self.tab_group.addButton(btn)
            self.tab_buttons[key] = btn
            flt.addWidget(btn)
        self.tab_buttons[self.TAB_ALL].setChecked(True)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: #E2E8F0;")
        flt.addWidget(sep)

        self.cb_filter = QComboBox()
        self.cb_filter.setMinimumWidth(102)
        self.cb_filter.addItem("全部状态", "ALL")
        for st in [
            CheckStatus.PASS.value,
            CheckStatus.REGION_RESTRICTED.value,
            CheckStatus.ACCESS_RESTRICTED.value,
            CheckStatus.RATE_LIMITED.value,
            CheckStatus.AUTH_FAILED.value,
            CheckStatus.CONNECT_FAILED.value,
            CheckStatus.UNCERTAIN.value,
            CheckStatus.UNTESTED.value,
        ]:
            self.cb_filter.addItem(st, st)
        self.cb_filter.currentIndexChanged.connect(self._apply_filters)
        flt.addWidget(self.cb_filter)

        self.cb_state_filter = QComboBox()
        self.cb_state_filter.setMinimumWidth(145)
        self.cb_state_filter.addItem("全部美国州", "ALL")
        self.cb_state_filter.currentIndexChanged.connect(self._apply_filters)
        flt.addWidget(self.cb_state_filter)

        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("搜索节点名、州名(加州/VA)、城市、运营商、IP...")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._apply_filters)
        flt.addWidget(self.ed_search, stretch=1)

        self.lbl_pass_chip = QLabel("通过 0")
        self.lbl_pass_chip.setStyleSheet("background:#E8F7EE; color:#137333; border-radius:11px; padding:3px 9px; font-weight:600; font-size:12px;")
        self.lbl_block_chip = QLabel("受限 0")
        self.lbl_block_chip.setStyleSheet("background:#FDECEC; color:#C62828; border-radius:11px; padding:3px 9px; font-weight:600; font-size:12px;")
        self.lbl_untested_chip = QLabel("未测 0")
        self.lbl_untested_chip.setStyleSheet("background:#F1F5F9; color:#64748B; border-radius:11px; padding:3px 9px; font-weight:600; font-size:12px;")
        flt.addWidget(self.lbl_pass_chip)
        flt.addWidget(self.lbl_block_chip)
        flt.addWidget(self.lbl_untested_chip)

        root.addWidget(flt_card)

        # ============================================================
        # Card 3 + Card 4 Splitter: Node Table + Detail & Connect Bar
        # ============================================================
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setHandleWidth(6)

        table_card = QFrame()
        table_card.setObjectName("Card")
        tv = QVBoxLayout(table_card)
        tv.setContentsMargins(1, 1, 1, 1)

        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(True)
        widths = [168, 52, 66, 60, 96, 92, 195, 116, 114, 62, 180]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)
        tv.addWidget(self.table)
        splitter.addWidget(table_card)

        # Bottom Detail Card with Quick-Connect Bar
        detail_card = QFrame()
        detail_card.setObjectName("Card")
        dv = QVBoxLayout(detail_card)
        dv.setContentsMargins(10, 7, 10, 7)
        dv.setSpacing(5)

        d_top = QHBoxLayout()
        self.lbl_sel_title = QLabel("选择任意节点查看判定证据，双击节点或点击右侧按钮即可直接切换连接")
        self.lbl_sel_title.setStyleSheet("font-weight: 700; color: #111827; font-size: 13px;")
        d_top.addWidget(self.lbl_sel_title)
        d_top.addStretch()

        self.btn_sel_connect = QPushButton("立即连接到此节点")
        self.btn_sel_connect.setObjectName("ObsidianBtn")
        self.btn_sel_connect.setEnabled(False)
        self.btn_sel_connect.clicked.connect(self._connect_selected_node)

        self.btn_sel_test = QPushButton("检测选中")
        self.btn_sel_test.setEnabled(False)
        self.btn_sel_test.clicked.connect(self._test_selected_nodes)

        self.btn_sel_purity = QPushButton("纯净度测试")
        self.btn_sel_purity.setToolTip("单独检测选中节点的 IP 纯净度（住宅家宽/机房/VPN 评分 + rDNS + Google 搜索风控），不拖慢日常 Gemini 检测")
        self.btn_sel_purity.setEnabled(False)
        self.btn_sel_purity.clicked.connect(self._test_selected_purity)

        self.btn_sel_pin = QPushButton("★ 收藏常用")
        self.btn_sel_pin.setEnabled(False)
        self.btn_sel_pin.clicked.connect(lambda: self._toggle_pin_selected(self._selected_node_names()))

        d_top.addWidget(self.btn_sel_connect)
        d_top.addWidget(self.btn_sel_test)
        d_top.addWidget(self.btn_sel_purity)
        d_top.addWidget(self.btn_sel_pin)
        dv.addLayout(d_top)

        self.txt_detail = QTextEdit()
        self.txt_detail.setReadOnly(True)
        self.txt_detail.setFont(QFont("Consolas", 9))
        self.txt_detail.setPlaceholderText("点击表格任意行，查看 Google 双源地区判定字段、美国州/城市定位与时区核验、运营商及使用记录。")
        dv.addWidget(self.txt_detail)
        splitter.addWidget(detail_card)

        splitter.setSizes([520, 150])
        root.addWidget(splitter, stretch=1)

        # Bottom Progress Bar
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setFormat("就绪 · 双击节点直接切换 v2rayN 连接，或点击「⚡ 快速推荐」数秒锁定可用节点")
        self.progress.setValue(0)
        root.addWidget(self.progress)

    # ============================================================
    # Live v2rayN Controller Integration
    # ============================================================
    def _refresh_live_connection_status(self, auto_launch_if_offline: bool = False) -> None:
        if not self.settings.v2rayn_dir:
            return
        st = get_live_status(self.settings.v2rayn_dir, timeout=0.6)
        self._live_state = st
        if st.online:
            port_tag = f"  :{st.mixed_port}" if st.mixed_port else ""
            self.btn_live_pill.setText(f"● 已连接：{st.current_node or '未知'}{port_tag} ▾")
            self.btn_live_pill.setStyleSheet(
                "QPushButton { background-color: #E8F7EE; color: #137333; border: 1px solid #BBF7D0; "
                "border-radius: 14px; padding: 5px 12px; font-weight: 700; font-size: 12px; } "
                "QPushButton:hover { background-color: #DCFCE7; } "
                "QPushButton::menu-indicator { image: none; }"
            )
            self.btn_start_v2.setVisible(False)
            self._sync_live_active_node(st.current_node)
            # On startup (when auto_launch_if_offline check runs once), also hide v2rayN taskbar window if configured
            if auto_launch_if_offline and self.settings.auto_hide_v2rayn_window:
                hidden = hide_v2rayn_window()
                if hidden > 0:
                    self.statusBar().showMessage("已自动将 v2rayN 主窗口隐藏到后台托盘（代理继续运行）")
        else:
            self.btn_live_pill.setText("○ v2rayN 后台未运行 ▾")
            self.btn_live_pill.setStyleSheet(
                "QPushButton { background-color: #FEF3C7; color: #B45309; border: 1px solid #FDE68A; "
                "border-radius: 14px; padding: 5px 12px; font-weight: 700; font-size: 12px; } "
                "QPushButton::menu-indicator { image: none; }"
            )
            self.btn_start_v2.setVisible(True)
            if auto_launch_if_offline:
                self._manual_launch_v2rayn(silent_auto=True)

    def _hide_v2rayn_now(self) -> None:
        cnt = hide_v2rayn_window()
        if cnt > 0:
            self.statusBar().showMessage("已将 v2rayN 窗口隐藏到后台/托盘，代理正常运行")
        else:
            self.statusBar().showMessage("v2rayN 窗口已在后台隐藏或未运行")

    def _show_v2rayn_now(self) -> None:
        if show_v2rayn_window():
            self.statusBar().showMessage("已恢复显示 v2rayN 原窗口")
        else:
            QMessageBox.information(self, "提示", "未检测到运行中的 v2rayN 窗口，可先点击「拉起 v2rayN 后台运行」。")

    def _sync_live_active_node(self, live_node: Optional[str]) -> None:
        if not live_node or live_node not in self.nodes_by_name:
            return
        changed = (live_node != self._last_seen_live_node)
        if not changed:
            return
        first_seen = self._last_seen_live_node is None
        self._last_seen_live_node = live_node
        # Auto-increment usage count on switch (or ensure >=1 on initial observation)
        if (not first_seen) or (live_node not in self.usage or self.usage[live_node].use_count == 0):
            self.storage.increment_usage(self.usage, live_node, 1)
        for n in self.nodes:
            n.is_active_in_v2rayn = (n.name == live_node)
        self._update_partition_counts()
        self._refresh_usage_cells()

    def _manual_launch_v2rayn(self, silent_auto: bool = False) -> None:
        if self._launch_thread is not None and self._launch_thread.isRunning():
            return
        self.btn_start_v2.setEnabled(False)
        self.btn_start_v2.setText("正在后台启动...")
        self.btn_live_pill.setText("◌ 正在后台拉起 v2rayN... ▾")
        self._launch_thread = LaunchV2RayNThread(
            self.settings.v2rayn_dir, hide_window=self.settings.auto_hide_v2rayn_window
        )
        self._launch_thread.finished_signal.connect(lambda ok, msg, st: self._on_v2rayn_launched(ok, msg, st, silent_auto))
        self._launch_thread.start()

    def _on_v2rayn_launched(self, ok: bool, msg: str, state: LiveProxyState, silent_auto: bool) -> None:
        self.btn_start_v2.setEnabled(True)
        self.btn_start_v2.setText("启动 v2rayN 后台")
        self._live_state = state
        if ok and state.online:
            self._refresh_live_connection_status(auto_launch_if_offline=False)
            self.statusBar().showMessage(msg)
        else:
            self._refresh_live_connection_status(auto_launch_if_offline=False)
            if not silent_auto:
                QMessageBox.warning(self, "启动提示", msg)

    def _connect_node(self, node_name: str) -> bool:
        if not node_name:
            return False
        if not self._live_state.online:
            reply = QMessageBox.question(
                self,
                "v2rayN 后台未运行",
                f"当前 v2rayN 尚未在后台运行，是否立即在后台启动后再连接到「{node_name}」？",
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._manual_launch_v2rayn(silent_auto=False)
            return False

        ok, msg = switch_live_node(self.settings.v2rayn_dir, node_name)
        if ok:
            self._last_seen_live_node = node_name
            self.storage.increment_usage(self.usage, node_name, 1)
            for n in self.nodes:
                n.is_active_in_v2rayn = (n.name == node_name)
            self._refresh_live_connection_status(auto_launch_if_offline=False)
            self._update_partition_counts()
            self._refresh_usage_cells()
            self._on_selection_changed()
            self.progress.setFormat(f"● 已热切换连接至：{node_name}（无需操作 v2rayN 界面）")
            self.statusBar().showMessage(msg)
            return True
        else:
            QMessageBox.warning(self, "切换失败", msg)
            return False

    def _connect_selected_node(self) -> None:
        sel = self._selected_node_names()
        if sel:
            self._connect_node(sel[0])

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        it = self.table.item(row, self.COL_NODE)
        if it:
            self._connect_node(it.data(Qt.ItemDataRole.UserRole))

    # ============================================================
    # Node Loading, Partitions, Filtering & Table Rendering
    # ============================================================
    def _favorite_nodes_sorted(self) -> List[NodeInfo]:
        favs = [n for n in self.nodes if (n.name in self.usage and self.usage[n.name].is_favorite)]
        favs.sort(
            key=lambda n: (
                0 if self.usage[n.name].pinned else 1,
                -self.usage[n.name].use_count,
                n.v2rayn_delay_ms if n.v2rayn_delay_ms is not None else 999999,
                n.name,
            )
        )
        return favs

    def _update_partition_counts(self) -> None:
        total = len(self.nodes)
        fav_cnt = len(self._favorite_nodes_sorted())
        us_cnt = sum(1 for n in self.nodes if is_us_node(n))
        other_cnt = total - us_cnt

        self.tab_buttons[self.TAB_ALL].setText(f"全部节点 ({total})")
        self.tab_buttons[self.TAB_FAV].setText(f"★ 常用 ({fav_cnt})")
        self.tab_buttons[self.TAB_US].setText(f"仅美国 ({us_cnt})")
        self.tab_buttons[self.TAB_OTHER].setText(f"其他地区 ({other_cnt})")

        self.btn_test_fav.setText(f"测常用 ({fav_cnt})")
        self.btn_test_us.setText(f"测美国 ({us_cnt})")

    def _switch_tab(self, tab_key: str) -> None:
        self.active_tab = tab_key
        if tab_key in self.tab_buttons:
            self.tab_buttons[tab_key].setChecked(True)
        self._apply_filters()

    def _refresh_state_filter_options(self) -> None:
        prev = self.cb_state_filter.currentData()
        counts = Counter(
            r.us_state_key
            for r in self.results.values()
            if r.us_state_key and r.status == CheckStatus.PASS.value
        )
        self.cb_state_filter.blockSignals(True)
        self.cb_state_filter.clear()
        self.cb_state_filter.addItem("全部美国州", "ALL")
        if counts:
            self.cb_state_filter.addItem(f"所有已定位美国州 ({sum(counts.values())})", "ALL_US_STATES")
            for state_key, cnt in counts.most_common():
                self.cb_state_filter.addItem(f"{state_key} [{cnt}]", state_key)
        idx = self.cb_state_filter.findData(prev)
        self.cb_state_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.cb_state_filter.blockSignals(False)

    def _load_nodes(self, reset_results: bool = True, is_startup: bool = False) -> None:
        auto_msg = ""
        ok, msg = validate_v2rayn_dir(self.settings.v2rayn_dir)
        if not ok:
            detected = auto_detect_v2rayn_dir(self.settings.v2rayn_dir)
            if detected:
                self.settings.v2rayn_dir = detected
                self.storage.save_settings(self.settings)
                ok = True
                auto_msg = f"（已自动定位：{detected}）"
            else:
                self.statusBar().showMessage(f"配置错误：{msg}")
                reply = QMessageBox.question(self, "未找到 v2rayN 目录", f"{msg}\n\n是否现在手动选择 v2rayN 安装目录？")
                if reply == QMessageBox.StandardButton.Yes:
                    chosen = QFileDialog.getExistingDirectory(self, "选择 v2rayN 安装目录（包含 bin\\velocore）")
                    if chosen and validate_v2rayn_dir(chosen)[0]:
                        self.settings.v2rayn_dir = chosen
                        self.storage.save_settings(self.settings)
                        ok = True
                    else:
                        return
                else:
                    return

        try:
            self.nodes = load_nodes_from_v2rayn(self.settings.v2rayn_dir)
            self.nodes_by_name = {n.name: n for n in self.nodes}
        except Exception as e:
            QMessageBox.critical(self, "读取节点失败", str(e))
            return

        if self._live_state.online and self._live_state.current_node:
            for n in self.nodes:
                n.is_active_in_v2rayn = (n.name == self._live_state.current_node)

        if reset_results:
            self.storage.clear_results()
            self.results = {n.name: CheckResult(node=n.name) for n in self.nodes}
            self.progress.setValue(0)
            self.progress.setFormat("节点列表与检测状态已重置（未测试）· 双击任意节点可直接连接")
        else:
            cached = self.storage.load_results(ttl_hours=self.settings.result_ttl_hours)
            self.results = {n.name: cached.get(n.name, CheckResult(node=n.name)) for n in self.nodes}

        self._update_partition_counts()
        self._refresh_state_filter_options()
        self._populate_table()
        self._update_stats()
        self.txt_detail.clear()
        self.statusBar().showMessage(f"已加载 {len(self.nodes)} 个节点（美国在前、其他地区在后）{auto_msg}")

    def _populate_table(self) -> None:
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.nodes))
        for row_idx, node in enumerate(self.nodes):
            res = self.results.get(node.name, CheckResult(node=node.name))
            self._write_row(row_idx, node, res)
        self.table.setSortingEnabled(was_sorting)
        self._apply_filters()

    def _refresh_usage_cells(self) -> None:
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, self.COL_NODE)
            if not it:
                continue
            name = it.data(Qt.ItemDataRole.UserRole)
            node = self.nodes_by_name.get(name)
            if node:
                self._write_row(r, node, self.results.get(name, CheckResult(node=name)))
        self.table.setSortingEnabled(was_sorting)
        self._apply_filters()

    def _find_row_by_node(self, node_name: str) -> int:
        for r in range(self.table.rowCount()):
            item = self.table.item(r, self.COL_NODE)
            if item and item.data(Qt.ItemDataRole.UserRole) == node_name:
                return r
        return -1

    def _write_row(self, row: int, node: NodeInfo, res: CheckResult) -> None:
        u = self.usage.get(node.name)
        is_fav = bool(u and u.is_favorite)
        prefix = "● " if node.is_active_in_v2rayn else ""
        it_name = SortableTableItem(f"{prefix}{node.name}", node.name.lower())
        it_name.setData(Qt.ItemDataRole.UserRole, node.name)
        if node.is_active_in_v2rayn:
            f = it_name.font()
            f.setBold(True)
            it_name.setFont(f)
            it_name.setForeground(QBrush(QColor("#137333")))
            it_name.setToolTip("当前 v2rayN 实时连接节点")

        grp_txt = "美国" if node.is_us else "其他"
        it_grp = SortableTableItem(grp_txt, (0 if node.is_us else 1, node.name.lower()))
        it_grp.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        it_grp.setForeground(QBrush(QColor("#0F766E" if node.is_us else "#64748B")))

        if u and u.pinned and u.use_count > 0:
            usage_txt = f"★ {u.use_count}次"
        elif u and u.pinned:
            usage_txt = "★ 常用"
        elif u and u.use_count > 0:
            usage_txt = f"{u.use_count}次"
        else:
            usage_txt = "-"
        usage_sort = (0 if (u and u.pinned) else 1, -(u.use_count if u else 0), node.name.lower())
        it_usage = SortableTableItem(usage_txt, usage_sort)
        it_usage.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if is_fav:
            it_usage.setForeground(QBrush(QColor("#7C3AED")))
            fu = it_usage.font()
            fu.setBold(True)
            it_usage.setFont(fu)

        delay_txt = f"{node.v2rayn_delay_ms} ms" if node.v2rayn_delay_ms is not None else "-"
        it_delay = SortableTableItem(delay_txt, node.v2rayn_delay_ms if node.v2rayn_delay_ms is not None else 999999)
        it_delay.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it_delay.setForeground(QBrush(QColor("#475569")))

        fg_hex, bg_hex, order = STATUS_STYLE.get(res.status, ("#333333", "#FFFFFF", 99))
        it_status = SortableTableItem(res.status, order)
        it_status.setForeground(QBrush(QColor(fg_hex)))
        it_status.setBackground(QBrush(QColor(bg_hex)))
        f_st = it_status.font()
        f_st.setBold(True)
        it_status.setFont(f_st)
        it_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        greg = res.google_region or "-"
        it_greg = SortableTableItem(greg, greg)
        it_greg.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        sub_txt = res.sub_region_label or "-"
        sub_sort = (0, res.us_state_code or "", (res.city or "").lower()) if res.us_state_code else (1, sub_txt.lower(), "")
        it_sub = SortableTableItem(sub_txt, sub_sort)
        if res.us_state_code:
            it_sub.setForeground(QBrush(QColor("#1D4ED8" if res.tz_consistent is not False else "#B45309")))
            if res.ip_org:
                it_sub.setToolTip(f"运营商/组织: {res.ip_org} | Google时区: {res.google_tz_label or '-'}")

        pur_txt = res.purity_label or "-"
        pur_sort = -(res.purity_score) if res.purity_score is not None else 999
        it_pur = SortableTableItem(pur_txt, pur_sort)
        it_pur.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if res.purity_score is not None:
            fp = it_pur.font()
            fp.setBold(True)
            it_pur.setFont(fp)
            if res.purity_score >= 85:
                it_pur.setForeground(QBrush(QColor("#137333")))
                it_pur.setBackground(QBrush(QColor("#E8F7EE")))
            elif res.purity_score >= 68:
                it_pur.setForeground(QBrush(QColor("#0F766E")))
                it_pur.setBackground(QBrush(QColor("#CCFBF1")))
            elif res.purity_score >= 45:
                it_pur.setForeground(QBrush(QColor("#B45309")))
                it_pur.setBackground(QBrush(QColor("#FEF3C7")))
            else:
                it_pur.setForeground(QBrush(QColor("#C62828")))
                it_pur.setBackground(QBrush(QColor("#FDECEC")))
            if res.purity_summary:
                it_pur.setToolTip(res.purity_summary)

        it_exit = SortableTableItem(res.exit_ip or "-", res.exit_ip or "")
        it_exit.setForeground(QBrush(QColor("#475569")))

        el_txt = f"{res.elapsed_ms} ms" if res.elapsed_ms > 0 else "-"
        it_el = SortableTableItem(el_txt, res.elapsed_ms if res.elapsed_ms > 0 else 999999)
        it_el.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it_el.setForeground(QBrush(QColor("#64748B")))

        it_sum = SortableTableItem(res.reason or "", res.reason or "")
        it_sum.setForeground(QBrush(QColor("#475569")))

        items = [it_name, it_grp, it_usage, it_delay, it_status, it_greg, it_sub, it_pur, it_exit, it_el, it_sum]
        for col, it in enumerate(items):
            self.table.setItem(row, col, it)

    def _apply_filters(self) -> None:
        status_filter = self.cb_filter.currentData()
        state_filter = self.cb_state_filter.currentData()
        keyword = self.ed_search.text().strip().lower()
        visible_cnt = 0

        for r in range(self.table.rowCount()):
            it_name = self.table.item(r, self.COL_NODE)
            if not it_name:
                continue
            node_name = it_name.data(Qt.ItemDataRole.UserRole)
            node = self.nodes_by_name.get(node_name)
            res = self.results.get(node_name, CheckResult(node=node_name))
            u = self.usage.get(node_name)

            show = True
            if self.active_tab == self.TAB_FAV:
                if not (u and u.is_favorite):
                    show = False
            elif self.active_tab == self.TAB_US:
                if not (node and is_us_node(node)):
                    show = False
            elif self.active_tab == self.TAB_OTHER:
                if node and is_us_node(node):
                    show = False

            if show and status_filter != "ALL" and res.status != status_filter:
                show = False
            if show and state_filter and state_filter != "ALL":
                if state_filter == "ALL_US_STATES":
                    if not (res.us_state_key and res.status == CheckStatus.PASS.value):
                        show = False
                elif res.us_state_key != state_filter:
                    show = False
            if show and keyword:
                haystack = " ".join(
                    [
                        node_name,
                        res.status,
                        res.google_region or "",
                        res.sub_region_label or "",
                        res.us_state_key or "",
                        res.us_state_name or "",
                        res.us_state_code or "",
                        res.city or "",
                        res.ip_org or "",
                        res.policies_country or "",
                        res.exit_ip or "",
                        res.reason or "",
                    ]
                ).lower()
                if keyword not in haystack:
                    show = False
            self.table.setRowHidden(r, not show)
            if show:
                visible_cnt += 1

        self.statusBar().showMessage(f"当前显示 {visible_cnt} / {len(self.nodes)} 个节点  |  双击节点直接切换 v2rayN 连接")

    def _update_stats(self) -> None:
        c = Counter(r.status for r in self.results.values())
        self.lbl_pass_chip.setText(f"通过 {c[CheckStatus.PASS.value]}")
        self.lbl_block_chip.setText(f"受限 {c[CheckStatus.REGION_RESTRICTED.value]}")
        self.lbl_untested_chip.setText(f"未测 {c[CheckStatus.UNTESTED.value]}")

    def _selected_node_names(self) -> List[str]:
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedRows()})
        names = []
        for r in rows:
            if not self.table.isRowHidden(r):
                it = self.table.item(r, self.COL_NODE)
                if it:
                    names.append(it.data(Qt.ItemDataRole.UserRole))
        return names

    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        sel = self._selected_node_names()
        running = self.worker is not None and self.worker.isRunning()

        if sel:
            act_conn = QAction(f"立即连接到「{sel[0]}」（切换 v2rayN）", self)
            act_conn.triggered.connect(lambda: self._connect_node(sel[0]))
            menu.addAction(act_conn)
            menu.addSeparator()

        act_rec = QAction("⚡ 快速推荐可用节点（常用 → 美国 → 其他，命中即停）", self)
        act_rec.setEnabled(bool(self.nodes) and not running)
        act_rec.triggered.connect(lambda: self._start_fast_recommend(reset_excludes=True))
        menu.addAction(act_rec)
        menu.addSeparator()

        act_sel = QAction(f"检测选中的 {len(sel)} 个节点 (Gemini 准入)", self)
        act_sel.setEnabled(bool(sel) and not running)
        act_sel.triggered.connect(self._test_selected_nodes)
        menu.addAction(act_sel)

        act_pur = QAction(f"单独测试选中 {len(sel)} 个节点的 IP 纯净度（住宅/机房/风控评分）", self)
        act_pur.setEnabled(bool(sel) and not running)
        act_pur.triggered.connect(self._test_selected_purity)
        menu.addAction(act_pur)

        fav_cnt = len(self._favorite_nodes_sorted())
        act_fav = QAction(f"检测常用节点 ({fav_cnt})", self)
        act_fav.setEnabled(fav_cnt > 0 and not running)
        act_fav.triggered.connect(self._test_favorite_nodes)
        menu.addAction(act_fav)

        us_cnt = sum(1 for n in self.nodes if is_us_node(n))
        act_us = QAction(f"检测全部美国节点 ({us_cnt})", self)
        act_us.setEnabled(us_cnt > 0 and not running)
        act_us.triggered.connect(self._test_us_nodes)
        menu.addAction(act_us)

        act_all = QAction(f"检测全部节点 ({len(self.nodes)})", self)
        act_all.setEnabled(bool(self.nodes) and not running)
        act_all.triggered.connect(self._test_all_nodes)
        menu.addAction(act_all)

        menu.addSeparator()
        act_pin = QAction("★ 收藏 / 取消收藏常用节点", self)
        act_pin.setEnabled(bool(sel))
        act_pin.triggered.connect(lambda: self._toggle_pin_selected(sel))
        menu.addAction(act_pin)

        act_reset_use = QAction("清零使用次数", self)
        act_reset_use.setEnabled(bool(sel))
        act_reset_use.triggered.connect(lambda: self._reset_usage_selected(sel))
        menu.addAction(act_reset_use)

        act_copy = QAction("复制节点名称", self)
        act_copy.setEnabled(bool(sel))
        act_copy.triggered.connect(lambda: QApplication.clipboard().setText("\n".join(sel)))
        menu.addAction(act_copy)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _toggle_pin_selected(self, names: List[str]) -> None:
        for n in names:
            self.storage.toggle_pin(self.usage, n)
        self._update_partition_counts()
        self._refresh_usage_cells()
        self._on_selection_changed()

    def _reset_usage_selected(self, names: List[str]) -> None:
        for n in names:
            self.storage.reset_usage(self.usage, n)
        self._update_partition_counts()
        self._refresh_usage_cells()
        self._on_selection_changed()

    def _on_selection_changed(self) -> None:
        sel = self._selected_node_names()
        running = self.worker is not None and self.worker.isRunning()
        has_sel = bool(sel)
        self.btn_sel_connect.setEnabled(has_sel)
        self.btn_sel_test.setEnabled(has_sel and not running)
        self.btn_sel_purity.setEnabled(has_sel and not running)
        self.btn_sel_pin.setEnabled(has_sel)

        if not sel:
            self.lbl_sel_title.setText("选择任意节点查看判定证据，双击节点或点击右侧按钮即可直接切换连接")
            self.txt_detail.clear()
            return

        name = sel[0]
        node = self.nodes_by_name.get(name)
        res = self.results.get(name, CheckResult(node=name))
        u = self.usage.get(name)
        self.btn_sel_pin.setText("★ 取消常用" if (u and u.pinned) else "★ 收藏常用")

        active_badge = "  [● 当前已连接]" if (node and node.is_active_in_v2rayn) else ""
        self.lbl_sel_title.setText(f"{name}{active_badge}   ·   {res.status}   ·   {res.sub_region_label or res.google_region or '未检测'}")

        tz_check_txt = (
            "一致 ✓" if res.tz_consistent is True
            else ("不一致 ⚠（GeoIP 州与 Google 时区存在偏差，请以 Google 时区为主）" if res.tz_consistent is False else "-")
        )
        usage_str = f"已使用 {u.use_count} 次" + (" · ★已收藏" if u.pinned else "") + (f" · 最近: {u.last_used_at}" if u.last_used_at else "") if u else "暂无使用记录"
        lines = [
            f"本地使用记录    : {usage_str}",
            f"Google 证据 #1  : gemini.google.com/app  ->  HTTP={res.gemini_http_status}, vXmutd={res.gemini_iso}, rtQCxc={res.gemini_tz_offset} ({res.google_tz_label or '-'})",
            f"Google 证据 #2  : policies.google.com    ->  Country version={res.policies_country or '-'} (ISO={res.policies_iso or '-'})",
            f"州/城市与运营商 : {res.us_state_key or '-'} / {res.city or '-'}   |   {res.ip_org or '-'}   |   时区核验: {tz_check_txt}",
            f"IP 纯净度评估   : {res.purity_summary or '未测试（按需点击上方「纯净度测试」单独评估，不拖慢 Gemini 检测）'}",
            f"出口 IP / 耗时  : {res.exit_ip or '-'}   |   {res.elapsed_ms} ms" + (f"   |   抢占复用自: {res.dedup_from}" if res.dedup_from else ""),
            f"判定依据与提示  : {res.reason or '尚未执行检测'}   {('(' + res.surface_note + ')') if res.surface_note else ''}",
        ]
        self.txt_detail.setPlainText("\n".join(lines))

    # ============================================================
    # Detection & Fast Recommend Execution
    # ============================================================
    def _get_optional_api_key(self) -> Optional[str]:
        if self.settings.detect_mode != DetectMode.API_ENHANCED.value:
            return None
        api_key = self.storage.load_api_key()
        if not api_key:
            reply = QMessageBox.question(self, "未配置 API Key", "当前为「API 增强模式」但未保存 Key，是否继续使用免认证双源检测？")
            if reply != QMessageBox.StandardButton.Yes:
                return "__ABORT__"
        return api_key

    def _set_running_ui(self, running: bool, total: int = 0, label_prefix: str = "检测中") -> None:
        for btn in (self.btn_recommend, self.btn_test_fav, self.btn_test_us, self.btn_test_all, self.btn_refresh, self.btn_settings):
            btn.setEnabled(not running)
        has_sel = bool(self._selected_node_names())
        self.btn_sel_test.setEnabled((not running) and has_sel)
        self.btn_sel_purity.setEnabled((not running) and has_sel)
        self.btn_cancel.setEnabled(running)
        if running:
            self.progress.setRange(0, max(1, total))
            self.progress.setValue(0)
            self.progress.setFormat(f"{label_prefix}：0 / {total} (%p%)")

    def _start_batch(self, target_nodes: List[NodeInfo]) -> None:
        if not target_nodes:
            QMessageBox.information(self, "提示", "没有可检测的节点。")
            return
        if self.worker is not None and self.worker.isRunning():
            return
        ok, msg = validate_v2rayn_dir(self.settings.v2rayn_dir)
        if not ok:
            QMessageBox.warning(self, "无法启动检测", msg)
            return
        api_key = self._get_optional_api_key()
        if api_key == "__ABORT__":
            return

        self._set_running_ui(True, len(target_nodes), "检测中")
        worker = CheckWorkerThread(target_nodes, self.settings, api_key=api_key)
        worker.node_started.connect(self._on_node_started)
        worker.node_finished.connect(self._on_node_finished)
        worker.batch_finished.connect(self._on_batch_finished)
        worker.error_occurred.connect(lambda err: QMessageBox.critical(self, "检测错误", err))
        self.worker = worker
        worker.start()

    def _start_fast_recommend(self, reset_excludes: bool = True) -> None:
        if not self.nodes:
            return
        if self.worker is not None and self.worker.isRunning():
            return
        ok, msg = validate_v2rayn_dir(self.settings.v2rayn_dir)
        if not ok:
            QMessageBox.warning(self, "无法启动", msg)
            return
        api_key = self._get_optional_api_key()
        if api_key == "__ABORT__":
            return

        if reset_excludes:
            self._recommend_excludes.clear()

        tiers = [
            ("第 1 级：常用节点", self._favorite_nodes_sorted()),
            ("第 2 级：美国节点", [n for n in self.nodes if is_us_node(n)]),
            ("第 3 级：其他地区节点", [n for n in self.nodes if not is_us_node(n)]),
        ]
        self._set_running_ui(True, len(self.nodes), "⚡ 快速推荐")
        worker = RecommendWorkerThread(tiers, self.settings, exclude_names=self._recommend_excludes, api_key=api_key)
        worker.tier_started.connect(lambda tname, cnt: self.progress.setFormat(f"⚡ 快速推荐 [{tname}，候选 {cnt} 个] 寻找中..."))
        worker.node_started.connect(self._on_node_started)
        worker.node_finished.connect(self._on_node_finished)
        worker.recommend_finished.connect(self._on_recommend_finished)
        worker.error_occurred.connect(lambda err: QMessageBox.critical(self, "快速推荐错误", err))
        self.worker = worker
        worker.start()

    def _test_selected_nodes(self) -> None:
        sel = self._selected_node_names()
        if sel:
            self._start_batch([self.nodes_by_name[n] for n in sel if n in self.nodes_by_name])

    def _test_selected_purity(self) -> None:
        sel = self._selected_node_names()
        if not sel:
            QMessageBox.information(self, "提示", "请先在列表中选中一个或多个节点。")
            return
        if self.worker is not None and self.worker.isRunning():
            return
        ok, msg = validate_v2rayn_dir(self.settings.v2rayn_dir)
        if not ok:
            QMessageBox.warning(self, "无法启动", msg)
            return
        targets = [self.nodes_by_name[n] for n in sel if n in self.nodes_by_name]
        self._set_running_ui(True, len(targets), "IP 纯净度评估")
        worker = PurityWorkerThread(targets, self.settings)
        worker.node_started.connect(self._on_purity_started)
        worker.node_finished.connect(self._on_purity_finished)
        worker.batch_finished.connect(self._on_purity_batch_finished)
        worker.error_occurred.connect(lambda err: QMessageBox.critical(self, "纯净度测试错误", err))
        self.worker = worker
        worker.start()

    def _on_purity_started(self, node_name: str) -> None:
        r = self._find_row_by_node(node_name)
        if r >= 0 and node_name in self.nodes_by_name:
            prev = self.results.get(node_name, CheckResult(node=node_name))
            testing = CheckResult.from_dict(prev.to_dict())
            testing.purity_label = "评估中..."
            testing.purity_score = None
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            self._write_row(r, self.nodes_by_name[node_name], testing)
            self.table.setSortingEnabled(was_sorting)

    def _on_purity_finished(self, pres: PurityResult, done: int, total: int) -> None:
        res = self.results.get(pres.node, CheckResult(node=pres.node))
        if pres.ok:
            res.purity_score = pres.score
            res.purity_label = pres.compact_label
            res.purity_summary = pres.summary
            if pres.exit_ip and not res.exit_ip:
                res.exit_ip = pres.exit_ip
            if pres.isp_org and not res.ip_org:
                res.ip_org = pres.isp_org
        else:
            res.purity_score = None
            res.purity_label = "失败"
            res.purity_summary = pres.error or "纯净度检测失败"
        self.results[pres.node] = res

        r = self._find_row_by_node(pres.node)
        if r >= 0 and pres.node in self.nodes_by_name:
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            self._write_row(r, self.nodes_by_name[pres.node], res)
            self.table.setSortingEnabled(was_sorting)

        self.progress.setValue(min(done, self.progress.maximum()))
        self.progress.setFormat(f"IP 纯净度评估：{done} / {total} (%p%)")
        sel = self._selected_node_names()
        if sel and sel[0] == pres.node:
            self._on_selection_changed()

    def _on_purity_batch_finished(self, cancelled: bool) -> None:
        self._cleanup_testing_rows()
        self._set_running_ui(False)
        self.progress.setFormat("纯净度评估已停止" if cancelled else "IP 纯净度评估完成 · 点击节点查看下方详细报告")
        self._on_selection_changed()

    def _test_favorite_nodes(self) -> None:
        favs = self._favorite_nodes_sorted()
        if not favs:
            QMessageBox.information(self, "提示", "暂无常用节点。你可以右键任意节点收藏，或连接使用后自动记入常用。")
            return
        self._start_batch(favs)

    def _test_us_nodes(self) -> None:
        self._start_batch([n for n in self.nodes if is_us_node(n)])

    def _test_all_nodes(self) -> None:
        self._start_batch(list(self.nodes))

    def _cancel_test(self) -> None:
        if self.worker and self.worker.isRunning():
            self.btn_cancel.setEnabled(False)
            self.progress.setFormat("正在停止并清理临时进程...")
            if hasattr(self.worker, "cancel"):
                self.worker.cancel()  # type: ignore

    def _on_node_started(self, node_name: str) -> None:
        r = self._find_row_by_node(node_name)
        if r >= 0 and node_name in self.nodes_by_name:
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            prev = self.results.get(node_name, CheckResult(node=node_name))
            testing = CheckResult.from_dict(prev.to_dict())
            testing.status = CheckStatus.TESTING.value
            testing.reason = "并发流式检测中..."
            self._write_row(r, self.nodes_by_name[node_name], testing)
            self.table.setSortingEnabled(was_sorting)

    def _on_node_finished(self, res: CheckResult, done: int, total: int) -> None:
        # Preserve any previously tested IP Purity fields so Purity->Gemini never wipes Purity!
        prev = self.results.get(res.node)
        if prev is not None:
            if res.purity_score is None and prev.purity_score is not None:
                res.purity_score = prev.purity_score
            if not res.purity_label and prev.purity_label:
                res.purity_label = prev.purity_label
            if not res.purity_summary and prev.purity_summary:
                res.purity_summary = prev.purity_summary
        self.results[res.node] = res
        r = self._find_row_by_node(res.node)
        if r >= 0 and res.node in self.nodes_by_name:
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            self._write_row(r, self.nodes_by_name[res.node], res)
            self.table.setSortingEnabled(was_sorting)
        self.progress.setValue(min(done, self.progress.maximum()))
        if not isinstance(self.worker, RecommendWorkerThread):
            self.progress.setFormat(f"检测中：{done} / {total} (%p%)")
        self._refresh_state_filter_options()
        self._update_stats()
        self._apply_filters()
        sel = self._selected_node_names()
        if sel and sel[0] == res.node:
            self._on_selection_changed()

    def _cleanup_testing_rows(self) -> None:
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        for node in self.nodes:
            res = self.results.get(node.name, CheckResult(node=node.name))
            if res.status == CheckStatus.TESTING.value:
                res.status = CheckStatus.UNTESTED.value
            r = self._find_row_by_node(node.name)
            if r >= 0:
                self._write_row(r, node, res)
        self.table.setSortingEnabled(was_sorting)

    def _on_batch_finished(self, cancelled: bool) -> None:
        self._cleanup_testing_rows()
        if self.settings.restore_last_results_on_startup:
            self.storage.save_results(self.results)
        self._refresh_state_filter_options()
        self._set_running_ui(False)
        self._update_stats()
        self._apply_filters()
        self.progress.setFormat("检测已停止" if cancelled else "检测完成 · 双击任意「准入通过」节点即可直接切换连接")

    def _select_and_focus_node(self, node_name: str) -> None:
        r = self._find_row_by_node(node_name)
        if r < 0:
            return
        if self.table.isRowHidden(r):
            self.cb_filter.setCurrentIndex(0)
            self.cb_state_filter.setCurrentIndex(0)
            self.ed_search.clear()
            self._switch_tab(self.TAB_ALL)
        r = self._find_row_by_node(node_name)
        if r >= 0:
            self.table.selectRow(r)
            self.table.scrollToItem(self.table.item(r, self.COL_NODE), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _on_recommend_finished(self, tier_name: Optional[str], winner: Optional[CheckResult], user_cancelled: bool) -> None:
        self._cleanup_testing_rows()
        self._refresh_state_filter_options()
        self._set_running_ui(False)
        self._update_stats()
        self._apply_filters()

        if user_cancelled:
            self.progress.setFormat("快速推荐已手动停止")
            return
        if winner is None:
            self.progress.setFormat("快速推荐完成：未找到更多可用节点")
            QMessageBox.information(self, "快速推荐", "已按「常用 → 美国 → 其他地区」全部检测完毕，未找到更多可用节点。")
            return

        self.progress.setFormat(f"⚡ 推荐命中 [{tier_name}]：{winner.node} ({winner.sub_region_label or winner.google_region})")
        self._select_and_focus_node(winner.node)
        self._recommend_excludes.add(winner.node)

        dlg = RecommendResultDialog(
            tier_name or "", winner, self.nodes_by_name.get(winner.node), self._live_state.online, self
        )
        dlg.exec()
        if dlg.action_taken == RecommendResultDialog.ACTION_CONNECT:
            if self._live_state.online:
                self._connect_node(winner.node)
            else:
                self.storage.increment_usage(self.usage, winner.node, 1)
                QApplication.clipboard().setText(winner.node)
                self._update_partition_counts()
                self._refresh_usage_cells()
        elif dlg.action_taken == RecommendResultDialog.ACTION_NEXT:
            self._start_fast_recommend(reset_excludes=False)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self.storage, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            old_dir = self.settings.v2rayn_dir
            self.settings = dlg.get_settings()
            self.storage.save_settings(self.settings)
            if self.settings.v2rayn_dir != old_dir:
                self._load_nodes(reset_results=True, is_startup=False)
                self._refresh_live_connection_status(auto_launch_if_offline=False)

    def _export(self, kind: str) -> None:
        visible_results = []
        for r in range(self.table.rowCount()):
            if not self.table.isRowHidden(r):
                it = self.table.item(r, self.COL_NODE)
                if it:
                    name = it.data(Qt.ItemDataRole.UserRole)
                    visible_results.append(self.results.get(name, CheckResult(node=name)))
        if not visible_results:
            QMessageBox.information(self, "提示", "当前无可导出的记录。")
            return
        if kind == "csv":
            path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", "gemini_check_results.csv", "CSV 文件 (*.csv)")
            if path:
                cnt = export_csv(visible_results, Path(path))
                QMessageBox.information(self, "导出成功", f"已导出 {cnt} 条记录到：\n{path}")
        elif kind == "json":
            path, _ = QFileDialog.getSaveFileName(self, "导出 JSON", "gemini_check_results.json", "JSON 文件 (*.json)")
            if path:
                cnt = export_json(visible_results, Path(path))
                QMessageBox.information(self, "导出成功", f"已导出 {cnt} 条记录到：\n{path}")
        elif kind == "passed":
            path, _ = QFileDialog.getSaveFileName(self, "导出准入通过节点", "gemini_passed_nodes.txt", "文本文件 (*.txt)")
            if path:
                cnt = export_passed_names(visible_results, Path(path))
                QMessageBox.information(self, "导出成功", f"已导出 {cnt} 个「准入通过」节点名称到：\n{path}")

    def closeEvent(self, event) -> None:
        self._live_timer.stop()
        if self.worker and self.worker.isRunning():
            if hasattr(self.worker, "cancel"):
                self.worker.cancel()  # type: ignore
            self.worker.wait(3000)
        if self.settings.restore_last_results_on_startup:
            self.storage.save_results(self.results)
        self.storage.save_usage(self.usage)
        super().closeEvent(event)


def launch_gui() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)
    ico = resolve_asset("black_tomato.ico") or resolve_asset("black_tomato.png")
    if ico:
        app.setWindowIcon(QIcon(str(ico)))
    win = MainWindow()
    win.show()
    return app.exec()
