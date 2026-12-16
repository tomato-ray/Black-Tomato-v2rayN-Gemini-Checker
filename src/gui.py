"""
PyQt6 Desktop GUI for v2rayN Gemini Region Availability Checker (v1.2.0).
"""
import asyncio
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QAction, QBrush, QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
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
    STATUS_STYLE,
)
from .storage import AppStorage, is_portable_mode
from .v2rayn_reader import auto_detect_v2rayn_dir, is_us_node, load_nodes_from_v2rayn, validate_v2rayn_dir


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


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, storage: AppStorage, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("检测设置")
        self.setMinimumWidth(560)
        self._settings = AppSettings.from_dict(settings.to_dict())
        self._storage = storage

        layout = QVBoxLayout(self)

        grp_path = QGroupBox("v2rayN 目录配置（只读，不修改原配置）")
        f_path = QHBoxLayout(grp_path)
        self.ed_dir = QLineEdit(self._settings.v2rayn_dir)
        btn_auto = QPushButton("自动检测")
        btn_auto.clicked.connect(self._auto_detect_dir)
        btn_browse = QPushButton("浏览...")
        btn_browse.clicked.connect(self._browse_dir)
        f_path.addWidget(self.ed_dir)
        f_path.addWidget(btn_auto)
        f_path.addWidget(btn_browse)
        layout.addWidget(grp_path)

        grp_params = QGroupBox("检测参数")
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
        self.sp_concurrency.setRange(1, 20)
        self.sp_concurrency.setValue(self._settings.max_concurrency)
        form.addRow("最大并发数量：", self.sp_concurrency)

        self.sp_retries = QSpinBox()
        self.sp_retries.setRange(0, 5)
        self.sp_retries.setValue(self._settings.retry_count)
        form.addRow("失败重试次数：", self.sp_retries)

        self.sp_ttl = QSpinBox()
        self.sp_ttl.setRange(0, 720)
        self.sp_ttl.setSuffix(" 小时 (0=不过期)")
        self.sp_ttl.setValue(self._settings.result_ttl_hours)
        form.addRow("检测结果有效期：", self.sp_ttl)

        self.sp_jitter = QSpinBox()
        self.sp_jitter.setRange(0, 2000)
        self.sp_jitter.setSingleStep(50)
        self.sp_jitter.setSuffix(" ms")
        self.sp_jitter.setValue(self._settings.request_jitter_ms)
        form.addRow("请求防风控抖动：", self.sp_jitter)

        self.chk_dedup = QCheckBox("启用同出口 IP 去重（共用落地 IP 的节点复用结果，大幅提速并防风控）")
        self.chk_dedup.setChecked(self._settings.dedup_exit_ip)
        form.addRow("", self.chk_dedup)
        layout.addWidget(grp_params)

        grp_api = QGroupBox("可选：Gemini API Key 安全配置（仅在「API 增强模式」下使用）")
        v_api = QVBoxLayout(grp_api)
        self.lbl_key_state = QLabel()
        self._refresh_key_state()
        v_api.addWidget(self.lbl_key_state)

        h_key = QHBoxLayout()
        self.ed_api_key = QLineEdit()
        self.ed_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_api_key.setPlaceholderText("留空则保持不变；输入新 Key 后点击保存（Windows DPAPI 加密存储）")
        btn_save_key = QPushButton("加密保存 Key")
        btn_save_key.clicked.connect(self._save_key)
        btn_del_key = QPushButton("清除 Key")
        btn_del_key.clicked.connect(self._delete_key)
        h_key.addWidget(self.ed_api_key)
        h_key.addWidget(btn_save_key)
        h_key.addWidget(btn_del_key)
        v_api.addLayout(h_key)

        note = QLabel("安全说明：API Key 仅使用当前 Windows 账户 DPAPI 加密存放在本地，绝不写入普通设置、日志或 Git。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #666; font-size: 11px;")
        v_api.addWidget(note)
        layout.addWidget(grp_api)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _refresh_key_state(self) -> None:
        if self._storage.has_api_key():
            self.lbl_key_state.setText("当前状态：已安全保存 API Key（DPAPI 加密）")
            self.lbl_key_state.setStyleSheet("color: #146C2E; font-weight: bold;")
        else:
            self.lbl_key_state.setText("当前状态：未配置 API Key（默认免认证双源检测无需配置）")
            self.lbl_key_state.setStyleSheet("color: #555;")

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
            QMessageBox.information(self, "提示", "请先输入 API Key。")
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
        self._settings.detect_mode = self.cb_mode.currentData()
        self._settings.timeout_seconds = float(self.sp_timeout.value())
        self._settings.max_concurrency = int(self.sp_concurrency.value())
        self._settings.retry_count = int(self.sp_retries.value())
        self._settings.result_ttl_hours = int(self.sp_ttl.value())
        self._settings.request_jitter_ms = int(self.sp_jitter.value())
        self._settings.dedup_exit_ip = self.chk_dedup.isChecked()
        self.accept()

    def get_settings(self) -> AppSettings:
        return self._settings


class MainWindow(QMainWindow):
    COL_NODE = 0
    COL_PROTO = 1
    COL_DELAY = 2
    COL_STATUS = 3
    COL_GREG = 4
    COL_SUBREG = 5
    COL_EXITIP = 6
    COL_ELAPSED = 7
    COL_TIME = 8
    COL_SUMMARY = 9

    HEADERS = [
        "节点名称",
        "协议",
        "原延迟",
        "Gemini 地区准入",
        "Google 识别地区",
        "细分地区(美国州/城市)",
        "实测出口 IP(参考)",
        "检测耗时",
        "检测时间",
        "判定摘要",
    ]

    def __init__(self, storage: Optional[AppStorage] = None) -> None:
        super().__init__()
        self.storage = storage or AppStorage()
        self.settings = self.storage.load_settings()
        self.nodes: List[NodeInfo] = []
        self.nodes_by_name: Dict[str, NodeInfo] = {}
        self.results: Dict[str, CheckResult] = {}
        self.worker: Optional[CheckWorkerThread] = None

        self.setWindowTitle(f"v2rayN Gemini 地区可用性检测工具 v{__version__}")
        self.resize(1380, 840)
        self._init_ui()
        self._load_nodes_and_cache()

    def _init_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(8)

        bar = QHBoxLayout()
        self.btn_refresh = QPushButton("刷新节点")
        self.btn_refresh.clicked.connect(self._load_nodes_and_cache)

        self.btn_test_sel = QPushButton("测试选中节点")
        self.btn_test_sel.clicked.connect(self._test_selected_nodes)

        self.btn_test_us = QPushButton("一键测试美国节点")
        self.btn_test_us.setStyleSheet(
            "QPushButton { background-color: #00796B; color: white; font-weight: bold; padding: 5px 12px; border-radius: 4px; } "
            "QPushButton:disabled { background-color: #80CBC4; }"
        )
        self.btn_test_us.clicked.connect(self._test_us_nodes)

        self.btn_test_all = QPushButton("一键测试全部")
        self.btn_test_all.setStyleSheet(
            "QPushButton { background-color: #1565C0; color: white; font-weight: bold; padding: 5px 12px; border-radius: 4px; } "
            "QPushButton:disabled { background-color: #90CAF9; }"
        )
        self.btn_test_all.clicked.connect(self._test_all_nodes)

        self.btn_cancel = QPushButton("取消测试")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setStyleSheet("QPushButton:enabled { background-color: #C62828; color: white; padding: 5px 10px; border-radius: 4px; }")
        self.btn_cancel.clicked.connect(self._cancel_test)

        self.btn_export = QPushButton("导出结果 ▾")
        export_menu = QMenu(self)
        act_csv = QAction("导出完整结果 (CSV / Excel)", self)
        act_csv.triggered.connect(lambda: self._export("csv"))
        act_json = QAction("导出完整诊断数据 (JSON)", self)
        act_json.triggered.connect(lambda: self._export("json"))
        act_txt = QAction("仅导出「准入通过」节点名称 (TXT)", self)
        act_txt.triggered.connect(lambda: self._export("passed"))
        export_menu.addAction(act_csv)
        export_menu.addAction(act_json)
        export_menu.addSeparator()
        export_menu.addAction(act_txt)
        self.btn_export.setMenu(export_menu)

        self.btn_settings = QPushButton("设置")
        self.btn_settings.clicked.connect(self._open_settings)

        bar.addWidget(self.btn_refresh)
        bar.addWidget(self.btn_test_sel)
        bar.addWidget(self.btn_test_us)
        bar.addWidget(self.btn_test_all)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_export)
        bar.addWidget(self.btn_settings)
        bar.addStretch()

        self.lbl_mode = QLabel()
        self.lbl_mode.setStyleSheet("color: #37474F; background: #ECEFF1; padding: 4px 8px; border-radius: 4px;")
        bar.addWidget(self.lbl_mode)
        root.addLayout(bar)

        flt = QHBoxLayout()
        flt.addWidget(QLabel("状态："))
        self.cb_filter = QComboBox()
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

        flt.addSpacing(8)
        flt.addWidget(QLabel("美国州："))
        self.cb_state_filter = QComboBox()
        self.cb_state_filter.setMinimumWidth(145)
        self.cb_state_filter.addItem("全部地区", "ALL")
        self.cb_state_filter.currentIndexChanged.connect(self._apply_filters)
        flt.addWidget(self.cb_state_filter)

        flt.addSpacing(10)
        flt.addWidget(QLabel("搜索："))
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("按节点名、州名(如 加州/CA/弗吉尼亚)、城市、运营商、IP 搜索...")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._apply_filters)
        flt.addWidget(self.ed_search, stretch=1)

        self.lbl_stats = QLabel()
        self.lbl_stats.setStyleSheet("font-weight: bold; color: #263238;")
        flt.addWidget(self.lbl_stats)
        root.addLayout(flt)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(True)
        widths = [175, 62, 64, 112, 108, 225, 155, 74, 134, 240]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

        splitter.addWidget(self.table)

        detail_box = QGroupBox("节点检测证据与详情（点击表格任意行查看）")
        dv = QVBoxLayout(detail_box)
        dv.setContentsMargins(8, 6, 8, 6)
        self.txt_detail = QTextEdit()
        self.txt_detail.setReadOnly(True)
        self.txt_detail.setFont(QFont("Consolas", 9))
        self.txt_detail.setPlaceholderText("选择节点后，这里将展示 Google 双源判定字段、美国州/城市定位与时区核验、运营商及服务差异说明。")
        dv.addWidget(self.txt_detail)
        splitter.addWidget(detail_box)

        splitter.setSizes([580, 185])
        root.addWidget(splitter, stretch=1)

        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setFormat("就绪")
        self.progress.setValue(0)
        root.addWidget(self.progress)

        self._update_mode_badge()

    def _update_mode_badge(self) -> None:
        label = DETECT_MODE_LABELS.get(self.settings.detect_mode, self.settings.detect_mode)
        dedup = "IP去重:开" if self.settings.dedup_exit_ip else "IP去重:关"
        portable = " | 便携模式" if is_portable_mode() else ""
        self.lbl_mode.setText(f"模式：{label} | 并发:{self.settings.max_concurrency} | {dedup}{portable}")

    def _refresh_state_filter_options(self) -> None:
        prev = self.cb_state_filter.currentData()
        counts = Counter(
            r.us_state_key
            for r in self.results.values()
            if r.us_state_key and r.status == CheckStatus.PASS.value
        )
        self.cb_state_filter.blockSignals(True)
        self.cb_state_filter.clear()
        self.cb_state_filter.addItem("全部地区", "ALL")
        if counts:
            self.cb_state_filter.addItem(f"全部美国已定位州 ({sum(counts.values())})", "ALL_US_STATES")
            for state_key, cnt in counts.most_common():
                self.cb_state_filter.addItem(f"{state_key} [{cnt}]", state_key)
        idx = self.cb_state_filter.findData(prev)
        self.cb_state_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.cb_state_filter.blockSignals(False)

    def _load_nodes_and_cache(self) -> None:
        auto_detected_msg = ""
        ok, msg = validate_v2rayn_dir(self.settings.v2rayn_dir)
        if not ok:
            detected = auto_detect_v2rayn_dir(self.settings.v2rayn_dir)
            if detected:
                self.settings.v2rayn_dir = detected
                self.storage.save_settings(self.settings)
                ok = True
                auto_detected_msg = f"（已自动定位本机 v2rayN 目录：{detected}）"
            else:
                self.statusBar().showMessage(f"配置错误：{msg}")
                reply = QMessageBox.question(
                    self,
                    "未找到 v2rayN 目录",
                    f"{msg}\n\n检测到可能是首次运行，是否现在手动选择 v2rayN 安装目录？",
                )
                if reply == QMessageBox.StandardButton.Yes:
                    chosen = QFileDialog.getExistingDirectory(self, "选择 v2rayN 安装目录（包含 bin\\velocore）")
                    if chosen:
                        ok2, msg2 = validate_v2rayn_dir(chosen)
                        if ok2:
                            self.settings.v2rayn_dir = chosen
                            self.storage.save_settings(self.settings)
                            ok = True
                        else:
                            QMessageBox.warning(self, "目录校验失败", msg2)
                            return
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

        us_count = sum(1 for n in self.nodes if is_us_node(n))
        self.btn_test_us.setText(f"一键测试美国节点 ({us_count})")
        self.btn_test_us.setToolTip(f"快速检测名称包含「美国 / US / USA」的全部 {us_count} 个节点并定位到具体美国州")

        cached = self.storage.load_results(ttl_hours=self.settings.result_ttl_hours)
        self.results = {n.name: cached.get(n.name, CheckResult(node=n.name)) for n in self.nodes}
        self._refresh_state_filter_options()
        self._populate_table()
        self._update_stats()
        self.statusBar().showMessage(
            f"已从 {self.settings.v2rayn_dir} 只读加载 {len(self.nodes)} 个节点"
            f"（其中美国节点 {us_count} 个，恢复 {len(cached)} 条有效缓存）{auto_detected_msg}"
        )

    def _populate_table(self) -> None:
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.nodes))
        for row_idx, node in enumerate(self.nodes):
            res = self.results.get(node.name, CheckResult(node=node.name))
            self._write_row(row_idx, node, res)
        self.table.setSortingEnabled(was_sorting)
        self._apply_filters()

    def _find_row_by_node(self, node_name: str) -> int:
        for r in range(self.table.rowCount()):
            item = self.table.item(r, self.COL_NODE)
            if item and item.data(Qt.ItemDataRole.UserRole) == node_name:
                return r
        return -1

    def _write_row(self, row: int, node: NodeInfo, res: CheckResult) -> None:
        display_name = f"★ {node.name}" if node.is_active_in_v2rayn else node.name
        it_name = SortableTableItem(display_name, node.name.lower())
        it_name.setData(Qt.ItemDataRole.UserRole, node.name)
        if node.is_active_in_v2rayn:
            f = it_name.font()
            f.setBold(True)
            it_name.setFont(f)
            it_name.setToolTip("当前 v2rayN 正在使用的活动节点（本工具检测过程不会影响它）")

        it_proto = SortableTableItem(node.protocol, node.protocol)
        delay_txt = f"{node.v2rayn_delay_ms} ms" if node.v2rayn_delay_ms is not None else "-"
        it_delay = SortableTableItem(delay_txt, node.v2rayn_delay_ms if node.v2rayn_delay_ms is not None else 999999)
        it_delay.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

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
            it_sub.setForeground(QBrush(QColor("#0D47A1" if res.tz_consistent is not False else "#B45309")))
            if res.ip_org:
                it_sub.setToolTip(f"运营商/组织: {res.ip_org} | Google时区: {res.google_tz_label or '-'}")

        exit_txt = f"{res.exit_ip} (CF:{res.cf_loc or '?'})" if res.exit_ip else "-"
        it_exit = SortableTableItem(exit_txt, res.exit_ip or "")

        el_txt = f"{res.elapsed_ms} ms" if res.elapsed_ms > 0 else "-"
        it_el = SortableTableItem(el_txt, res.elapsed_ms if res.elapsed_ms > 0 else 999999)
        it_el.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        it_time = SortableTableItem(res.checked_at or "-", res.checked_ts)
        it_sum = SortableTableItem(res.reason or "", res.reason or "")

        items = [it_name, it_proto, it_delay, it_status, it_greg, it_sub, it_exit, it_el, it_time, it_sum]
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
            res = self.results.get(node_name, CheckResult(node=node_name))
            show = True
            if status_filter != "ALL" and res.status != status_filter:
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
                        res.cf_loc or "",
                        res.reason or "",
                    ]
                ).lower()
                if keyword not in haystack:
                    show = False
            self.table.setRowHidden(r, not show)
            if show:
                visible_cnt += 1

        self.statusBar().showMessage(f"当前显示 {visible_cnt} / {len(self.nodes)} 个节点")

    def _update_stats(self) -> None:
        c = Counter(r.status for r in self.results.values())
        self.lbl_stats.setText(
            f"总计:{len(self.nodes)} | "
            f"通过:{c[CheckStatus.PASS.value]} | "
            f"地区受限:{c[CheckStatus.REGION_RESTRICTED.value]} | "
            f"风控/限流:{c[CheckStatus.ACCESS_RESTRICTED.value] + c[CheckStatus.RATE_LIMITED.value]} | "
            f"连接失败:{c[CheckStatus.CONNECT_FAILED.value]} | "
            f"无法确定:{c[CheckStatus.UNCERTAIN.value]} | "
            f"未测试:{c[CheckStatus.UNTESTED.value]}"
        )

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

        act_sel = QAction(f"Gemini 地区可用性测试（测试选中 {len(sel)} 个节点）", self)
        act_sel.setEnabled(bool(sel) and not running)
        act_sel.triggered.connect(self._test_selected_nodes)
        menu.addAction(act_sel)

        us_cnt = sum(1 for n in self.nodes if is_us_node(n))
        act_us = QAction(f"Gemini 地区可用性测试（一键测试美国节点 {us_cnt} 个）", self)
        act_us.setEnabled(us_cnt > 0 and not running)
        act_us.triggered.connect(self._test_us_nodes)
        menu.addAction(act_us)

        act_all = QAction(f"Gemini 地区可用性测试（一键测试全部 {len(self.nodes)} 个节点）", self)
        act_all.setEnabled(bool(self.nodes) and not running)
        act_all.triggered.connect(self._test_all_nodes)
        menu.addAction(act_all)

        act_cancel = QAction("取消正在进行的测试", self)
        act_cancel.setEnabled(running)
        act_cancel.triggered.connect(self._cancel_test)
        menu.addAction(act_cancel)

        menu.addSeparator()
        act_copy = QAction("复制选中节点名称", self)
        act_copy.setEnabled(bool(sel))
        act_copy.triggered.connect(lambda: QApplication.clipboard().setText("\n".join(sel)))
        menu.addAction(act_copy)

        act_clear = QAction("重置选中节点检测结果", self)
        act_clear.setEnabled(bool(sel) and not running)
        act_clear.triggered.connect(lambda: self._clear_selected(sel))
        menu.addAction(act_clear)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _clear_selected(self, names: List[str]) -> None:
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        for name in names:
            self.results[name] = CheckResult(node=name)
            r = self._find_row_by_node(name)
            if r >= 0 and name in self.nodes_by_name:
                self._write_row(r, self.nodes_by_name[name], self.results[name])
        self.table.setSortingEnabled(was_sorting)
        self.storage.save_results(self.results)
        self._refresh_state_filter_options()
        self._update_stats()
        self._apply_filters()

    def _on_selection_changed(self) -> None:
        sel = self._selected_node_names()
        if not sel:
            self.txt_detail.clear()
            return
        name = sel[0]
        node = self.nodes_by_name.get(name)
        res = self.results.get(name, CheckResult(node=name))
        tz_check_txt = (
            "一致 ✓" if res.tz_consistent is True
            else ("不一致 ⚠（GeoIP 州与 Google 时区存在偏差，请以 Google 时区为主）" if res.tz_consistent is False else "-")
        )
        lines = [
            f"节点名称        : {name}{'  [★ 当前 v2rayN 活动节点]' if (node and node.is_active_in_v2rayn) else ''}",
            f"Gemini 地区准入 : {res.status}    |    Google 识别地区: {res.google_region or '-'}    |    细分地区: {res.sub_region_label or '-'}",
            f"检测模式        : {DETECT_MODE_LABELS.get(res.detect_mode, res.detect_mode)}",
            f"检测时间 / 耗时 : {res.checked_at or '未测试'}    |    {res.elapsed_ms} ms"
            + (f"    |    IP去重复用自: {res.dedup_from}" if res.dedup_from else ""),
            "-" * 92,
            f"[Google 判定证据 #1] gemini.google.com/app : HTTP={res.gemini_http_status}, vXmutd={res.gemini_iso}, rtQCxc={res.gemini_tz_offset} ({res.google_tz_label or '-'})",
            f"[Google 判定证据 #2] policies.google.com   : Country version={res.policies_country or '-'} (ISO={res.policies_iso or '-'})",
            f"[州/城市辅助定位]    州/城市={res.us_state_key or '-'} / {res.city or '-'} | 运营商={res.ip_org or '-'} | 时区交叉核验={tz_check_txt}",
        ]
        if res.api_status:
            lines.append(f"[可选 API Key 证据]  generativelanguage API: {res.api_status} ({res.api_detail or '-'})")
        lines.extend(
            [
                f"[辅助参考(非依据)]   实测出口 IP={res.exit_ip or '-'} (CF={res.cf_loc or '-'}) | v2rayN 原标注={node.v2rayn_ip_info if node else '-'}",
                "-" * 92,
                f"判定依据        : {res.reason or '尚未执行检测'}",
                f"服务差异提示    : {res.surface_note or '-'}",
            ]
        )
        self.txt_detail.setPlainText("\n".join(lines))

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

        api_key = None
        if self.settings.detect_mode == DetectMode.API_ENHANCED.value:
            api_key = self.storage.load_api_key()
            if not api_key:
                reply = QMessageBox.question(
                    self,
                    "未配置 API Key",
                    "当前设置为「API 增强模式」，但未保存 Gemini API Key。\n是否继续以「免认证双源模式」执行检测？",
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

        self._set_running_ui(True, len(target_nodes))
        self.worker = CheckWorkerThread(target_nodes, self.settings, api_key=api_key)
        self.worker.node_started.connect(self._on_node_started)
        self.worker.node_finished.connect(self._on_node_finished)
        self.worker.batch_finished.connect(self._on_batch_finished)
        self.worker.error_occurred.connect(lambda err: QMessageBox.critical(self, "检测错误", err))
        self.worker.start()

    def _set_running_ui(self, running: bool, total: int = 0) -> None:
        self.btn_refresh.setEnabled(not running)
        self.btn_test_sel.setEnabled(not running)
        self.btn_test_us.setEnabled(not running)
        self.btn_test_all.setEnabled(not running)
        self.btn_settings.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        if running:
            self.progress.setRange(0, max(1, total))
            self.progress.setValue(0)
            self.progress.setFormat(f"检测中：0 / {total} (%p%)")

    def _test_selected_nodes(self) -> None:
        sel = self._selected_node_names()
        if not sel:
            QMessageBox.information(self, "提示", "请先在列表中选中一个或多个节点。")
            return
        targets = [self.nodes_by_name[n] for n in sel if n in self.nodes_by_name]
        self._start_batch(targets)

    def _test_us_nodes(self) -> None:
        targets = [n for n in self.nodes if is_us_node(n)]
        if not targets:
            QMessageBox.information(self, "提示", "当前节点列表中未匹配到名称含「美国 / US / USA」的节点。")
            return
        self._start_batch(targets)

    def _test_all_nodes(self) -> None:
        self._start_batch(list(self.nodes))

    def _cancel_test(self) -> None:
        if self.worker and self.worker.isRunning():
            self.btn_cancel.setEnabled(False)
            self.progress.setFormat("正在取消并清理临时代理进程...")
            self.worker.cancel()

    def _on_node_started(self, node_name: str) -> None:
        r = self._find_row_by_node(node_name)
        if r >= 0 and node_name in self.nodes_by_name:
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            prev = self.results.get(node_name, CheckResult(node=node_name))
            testing = CheckResult.from_dict(prev.to_dict())
            testing.status = CheckStatus.TESTING.value
            testing.reason = "正在通过隔离临时内核检测..."
            self._write_row(r, self.nodes_by_name[node_name], testing)
            self.table.setSortingEnabled(was_sorting)

    def _on_node_finished(self, res: CheckResult, done: int, total: int) -> None:
        self.results[res.node] = res
        r = self._find_row_by_node(res.node)
        if r >= 0 and res.node in self.nodes_by_name:
            was_sorting = self.table.isSortingEnabled()
            self.table.setSortingEnabled(False)
            self._write_row(r, self.nodes_by_name[res.node], res)
            self.table.setSortingEnabled(was_sorting)
        self.progress.setValue(done)
        self.progress.setFormat(f"检测中：{done} / {total} (%p%)")
        self._refresh_state_filter_options()
        self._update_stats()
        self._apply_filters()
        sel = self._selected_node_names()
        if sel and sel[0] == res.node:
            self._on_selection_changed()

    def _on_batch_finished(self, cancelled: bool) -> None:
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

        self.storage.save_results(self.results)
        self._refresh_state_filter_options()
        self._set_running_ui(False)
        self._update_stats()
        self._apply_filters()
        self.progress.setFormat("检测已取消（已保存已完成结果并清理临时进程）" if cancelled else "检测完成（结果已自动缓存）")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self.storage, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            old_dir = self.settings.v2rayn_dir
            self.settings = dlg.get_settings()
            self.storage.save_settings(self.settings)
            self._update_mode_badge()
            if self.settings.v2rayn_dir != old_dir:
                self._load_nodes_and_cache()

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
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(3000)
        self.storage.save_results(self.results)
        super().closeEvent(event)


def launch_gui() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    return app.exec()
