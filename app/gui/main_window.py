from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from dotenv import load_dotenv

from app.core.controller import AppController
from app.core.schemas import SimulationRunResult
from app.utils.errors import SimulationCancelledError
from app.utils.file_utils import model_to_dict


class SimulationWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    canceled = Signal(str)
    status = Signal(str)
    monitor = Signal(str)

    def __init__(
        self,
        company_name: str,
        event: str,
        mode: str,
        language: str,
        bypass_cache: bool,
        default_model: str,
        high_quality_model: str,
        web_search_tool: str,
        timeout_seconds: int,
        stream_api_output: bool,
    ) -> None:
        super().__init__()
        self.company_name = company_name
        self.event = event
        self.mode = mode
        self.language = language
        self.bypass_cache = bypass_cache
        self.default_model = default_model
        self.high_quality_model = high_quality_model
        self.web_search_tool = web_search_tool
        self.timeout_seconds = timeout_seconds
        self.stream_api_output = stream_api_output
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()
        self.status.emit("Stop requested: waiting for current step to cancel...")
        self.monitor.emit("\n[cancel] Stop requested by user.\n")

    @Slot()
    def run(self) -> None:
        try:
            if self.cancel_event.is_set():
                raise SimulationCancelledError("Simulation stopped before worker start.")
            self.status.emit("Worker started: preparing controller...")
            self.monitor.emit("[worker] Worker thread started.\n")
            self.monitor.emit(
                "[worker] Options: "
                f"mode={self.mode}, language={self.language}, bypass_cache={self.bypass_cache}, "
                f"fast_model={self.default_model}, hq_model={self.high_quality_model}, "
                f"web_search={'on' if self.web_search_tool else 'off'}, "
                f"timeout={self.timeout_seconds}s, stream={self.stream_api_output}\n"
            )
            controller = AppController(
                default_model=self.default_model,
                high_quality_model=self.high_quality_model,
                web_search_tool=self.web_search_tool,
                timeout_seconds=self.timeout_seconds,
            )
            self.status.emit("Controller ready: starting simulation pipeline...")
            self.monitor.emit("[worker] Controller ready.\n")
            result = controller.run_simulation(
                company_name=self.company_name,
                event=self.event,
                mode=self.mode,
                language=self.language,
                bypass_cache=self.bypass_cache,
                status_callback=self.status.emit,
                monitor_callback=self.monitor.emit,
                stream_api_output=self.stream_api_output,
                cancel_event=self.cancel_event,
            )
            if self.cancel_event.is_set():
                raise SimulationCancelledError("Simulation stopped by user.")
            self.finished.emit(result)
        except SimulationCancelledError as exc:
            self.canceled.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        load_dotenv()
        self.setWindowTitle("Corporate Persona Simulator v0.1")
        self.resize(1080, 760)

        self.current_result: SimulationRunResult | None = None
        self.worker_thread: threading.Thread | None = None
        self.worker: SimulationWorker | None = None
        self.elapsed_seconds = 0

        self.company_input = QLineEdit()
        self.company_input.setReadOnly(True)
        self.company_input.setText("NVIDIA")
        self.company_input.setPlaceholderText("Choose a company preset below.")
        self.company_buttons: list[QPushButton] = []
        for company in (
            "NVIDIA",
            "SK hynix",
            "Samsung Electronics",
            "TSMC",
            "Google",
            "Microsoft",
            "Apple",
        ):
            button = QPushButton(company)
            button.setObjectName("CompanyPresetButton")
            button.setCheckable(True)
            button.setChecked(company == "NVIDIA")
            button.clicked.connect(lambda checked=False, value=company: self.select_company(value))
            self.company_buttons.append(button)

        self.event_input = QTextEdit()
        self.event_input.setPlaceholderText(
            "Example: HBM supply shortage gets worse while AI GPU demand remains strong."
        )
        self.event_input.setMinimumHeight(90)

        self.fast_mode_radio = QRadioButton("Fast / Low-cost: cheaper, quicker")
        self.fast_mode_radio.setChecked(True)
        self.high_quality_radio = QRadioButton("High-quality: deeper simulation")

        self.bypass_cache_checkbox = QCheckBox("Bypass cache and analyze again")
        self.english_checkbox = QCheckBox("Force English output")
        self.web_search_checkbox = QCheckBox("Use web search")
        self.web_search_checkbox.setChecked(True)
        self.stream_monitor_checkbox = QCheckBox("Stream API output to Monitor")
        self.stream_monitor_checkbox.setChecked(True)

        self.fast_model_combo = QComboBox()
        self.high_quality_model_combo = QComboBox()
        model_options = [
            "gpt-5.4-mini",
            "gpt-5.4",
            "gpt-5.5",
        ]
        base_url = os.getenv("OPENAI_BASE_URL", "")
        if "generativelanguage" in base_url:
            model_options = [
                "gemini-flash-lite-latest",
                "gemini-flash-latest",
                "gemini-pro-latest",
                *model_options,
            ]
        if "groq" in base_url:
            model_options = [
                "llama-3.3-70b-versatile",
                "openai/gpt-oss-120b",
                "openai/gpt-oss-20b",
                "llama-3.1-8b-instant",
                *model_options,
            ]
        for combo in (self.fast_model_combo, self.high_quality_model_combo):
            combo.addItems(model_options)
            combo.setEditable(True)
        self.fast_model_combo.setCurrentText(os.getenv("DEFAULT_MODEL", "gpt-5.4-mini"))
        self.high_quality_model_combo.setCurrentText(os.getenv("HIGH_QUALITY_MODEL", "gpt-5.5"))

        self.timeout_spinbox = QSpinBox()
        self.timeout_spinbox.setRange(30, 600)
        self.timeout_spinbox.setSingleStep(30)
        self.timeout_spinbox.setSuffix(" sec")
        self.timeout_spinbox.setValue(int(float(os.getenv("OPENAI_TIMEOUT_SECONDS", "120"))))

        self.run_button = QPushButton("Run Analysis")
        self.run_button.clicked.connect(self.start_simulation)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_simulation)
        self.stop_button.setObjectName("StopButton")
        self.stop_button.setEnabled(False)

        self.status_label = QLabel("Ready: enter a company and event, then click Run Analysis.")
        self.status_label.setObjectName("StatusLabel")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(False)
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.setInterval(1000)
        self.elapsed_timer.timeout.connect(self.update_elapsed_status)
        self.last_status_message = "Ready"

        self.tabs = QTabWidget()
        self.markdown_view = QPlainTextEdit()
        self.prompt_view = QPlainTextEdit()
        self.json_view = QPlainTextEdit()
        self.evidence_view = QPlainTextEdit()
        self.monitor_view = QPlainTextEdit()
        for view in (self.markdown_view, self.prompt_view, self.json_view, self.evidence_view, self.monitor_view):
            view.setReadOnly(True)
            view.setLineWrapMode(QPlainTextEdit.WidgetWidth)

        self.markdown_view.setPlaceholderText("The readable Markdown report will appear here after analysis.")
        self.prompt_view.setPlaceholderText("The context bundle used for the simulation will appear here after analysis.")
        self.json_view.setPlaceholderText("The structured JSON result will appear here after analysis.")
        self.evidence_view.setPlaceholderText("Search evidence and uncertainty notes will appear here after analysis.")
        self.monitor_view.setPlaceholderText("Live API request, stream, retry, cache, and timeout messages will appear here.")

        self.tabs.addTab(self.markdown_view, "Report")
        self.tabs.addTab(self.prompt_view, "Context")
        self.tabs.addTab(self.json_view, "JSON")
        self.tabs.addTab(self.evidence_view, "Evidence")
        self.tabs.addTab(self.monitor_view, "Monitor")

        self.save_markdown_button = QPushButton("Save Markdown")
        self.save_markdown_button.clicked.connect(self.save_markdown)
        self.save_prompt_button = QPushButton("Save Context")
        self.save_prompt_button.clicked.connect(self.save_prompt)
        self.save_json_button = QPushButton("Save JSON")
        self.save_json_button.clicked.connect(self.save_json)
        self._set_save_buttons_enabled(False)

        self.setCentralWidget(self._build_layout())
        self._apply_style()

    def _build_layout(self) -> QWidget:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        input_group = QGroupBox("1. Input: describe the company and event")
        input_layout = QGridLayout(input_group)
        input_layout.setColumnStretch(1, 1)
        input_layout.addWidget(QLabel("Selected company"), 0, 0)
        input_layout.addWidget(self.company_input, 0, 1)
        input_layout.addWidget(self._hint("Click one of the preset company buttons below."), 0, 2)

        company_row = QHBoxLayout()
        for button in self.company_buttons:
            company_row.addWidget(button)
        company_row.addStretch()
        input_layout.addWidget(QLabel("Company presets"), 1, 0)
        input_layout.addLayout(company_row, 1, 1, 1, 2)

        input_layout.addWidget(QLabel("Event or scenario"), 2, 0)
        input_layout.addWidget(self.event_input, 2, 1)
        input_layout.addWidget(
            self._hint("Describe the market event, risk, regulation, supply issue, or leadership change."),
            2,
            2,
        )

        mode_row = QHBoxLayout()
        mode_row.addWidget(self.fast_mode_radio)
        mode_row.addWidget(self.high_quality_radio)
        mode_row.addSpacing(24)
        mode_row.addWidget(self.bypass_cache_checkbox)
        mode_row.addWidget(self.english_checkbox)
        mode_row.addStretch()
        input_layout.addWidget(QLabel("Run options"), 3, 0)
        input_layout.addLayout(mode_row, 3, 1)

        api_options_row = QHBoxLayout()
        api_options_row.addWidget(QLabel("Fast model"))
        api_options_row.addWidget(self.fast_model_combo)
        api_options_row.addSpacing(12)
        api_options_row.addWidget(QLabel("HQ model"))
        api_options_row.addWidget(self.high_quality_model_combo)
        api_options_row.addSpacing(12)
        api_options_row.addWidget(QLabel("Timeout"))
        api_options_row.addWidget(self.timeout_spinbox)
        api_options_row.addStretch()
        input_layout.addWidget(QLabel("API options"), 4, 0)
        input_layout.addLayout(api_options_row, 4, 1, 1, 2)

        monitor_options_row = QHBoxLayout()
        monitor_options_row.addWidget(self.web_search_checkbox)
        monitor_options_row.addWidget(self.stream_monitor_checkbox)
        monitor_options_row.addStretch()
        input_layout.addWidget(QLabel("Monitor options"), 5, 0)
        input_layout.addLayout(monitor_options_row, 5, 1, 1, 2)

        action_row = QHBoxLayout()
        action_row.addWidget(self.run_button)
        action_row.addWidget(self.stop_button)
        action_row.addWidget(self.status_label)
        action_row.addWidget(self.progress_bar)
        action_row.addStretch()

        output_group = QGroupBox("2. Output: read or save the generated simulation")
        output_layout = QVBoxLayout(output_group)
        output_layout.addWidget(
            self._hint(
                "Report is the human-readable result. Context is the layered input bundle. JSON is the full structured data. Evidence shows sources and unknowns."
                " Monitor shows live API events and streamed model output."
            )
        )
        output_layout.addWidget(self.tabs, stretch=1)

        save_row = QHBoxLayout()
        save_row.addStretch()
        save_row.addWidget(self.save_markdown_button)
        save_row.addWidget(self.save_prompt_button)
        save_row.addWidget(self.save_json_button)

        layout.addWidget(input_group)
        layout.addLayout(action_row)
        layout.addWidget(output_group, stretch=1)
        layout.addLayout(save_row)
        return root

    @staticmethod
    def _hint(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("HintLabel")
        label.setWordWrap(True)
        return label

    def _apply_style(self) -> None:
        self.setStyleSheet(
            """
            * {
                color: #1f2933;
                font-family: "Segoe UI", Arial, sans-serif;
                font-size: 10.5pt;
            }
            QMainWindow {
                background: #f3f5f8;
            }
            QWidget {
                background: #f3f5f8;
                color: #1f2933;
            }
            QGroupBox {
                border: 1px solid #d5dae3;
                border-radius: 6px;
                margin-top: 12px;
                padding: 14px;
                font-weight: 600;
                color: #17212b;
                background: #f8fafc;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
                color: #17212b;
                background: #f8fafc;
            }
            QLabel {
                color: #25313d;
                background: transparent;
            }
            QLabel#HintLabel {
                color: #536273;
                font-size: 9.2pt;
                font-weight: 400;
            }
            QLabel#StatusLabel {
                color: #30475e;
                font-weight: 600;
                padding-left: 8px;
            }
            QRadioButton, QCheckBox {
                color: #25313d;
                background: transparent;
                spacing: 7px;
            }
            QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
                background: #ffffff;
                border: 1px solid #c9ced8;
                border-radius: 4px;
                padding: 7px;
                font-family: Consolas, "Segoe UI", sans-serif;
                font-size: 10.5pt;
                color: #111827;
                selection-background-color: #cfe8ff;
                selection-color: #111827;
            }
            QPushButton {
                background: #254e70;
                color: #ffffff;
                border: 0;
                border-radius: 4px;
                padding: 8px 14px;
                font-weight: 600;
            }
            QPushButton:disabled {
                background: #aeb6c2;
                color: #ffffff;
            }
            QPushButton#StopButton {
                background: #9f2f2f;
            }
            QPushButton#StopButton:disabled {
                background: #c8a9a9;
            }
            QPushButton#CompanyPresetButton {
                background: #ffffff;
                color: #17405f;
                border: 1px solid #b8c5d3;
                padding: 7px 11px;
            }
            QPushButton#CompanyPresetButton:checked {
                background: #dbeafe;
                border: 1px solid #367bb7;
                color: #0f2f4a;
            }
            QProgressBar {
                min-width: 140px;
                max-width: 220px;
                height: 12px;
                border: 1px solid #cbd3df;
                border-radius: 4px;
                background: #ffffff;
            }
            QProgressBar::chunk {
                background: #2f7cb7;
                border-radius: 4px;
            }
            QTabWidget::pane {
                border: 1px solid #d5dae3;
                background: #ffffff;
            }
            QTabBar::tab {
                background: #e8edf3;
                color: #25313d;
                border: 1px solid #cbd3df;
                border-bottom: 0;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                padding: 8px 16px;
                min-width: 92px;
            }
            QTabBar::tab:selected {
                background: #ffffff;
                color: #0f2f4a;
                font-weight: 700;
            }
            QTabBar::tab:!selected {
                margin-top: 2px;
            }
            """
        )

    @Slot()
    def start_simulation(self) -> None:
        company_name = self.company_input.text().strip()
        event = self.event_input.toPlainText().strip()
        if not company_name or not event:
            QMessageBox.warning(self, "Missing input", "Enter both company name and event.")
            return

        mode = "high_quality" if self.high_quality_radio.isChecked() else "fast"
        language = "english" if self.english_checkbox.isChecked() else "default"
        self.current_result = None
        self._set_running(True)
        self._set_save_buttons_enabled(False)
        self.markdown_view.setPlainText("")
        self.prompt_view.setPlainText("")
        self.json_view.setPlainText("")
        self.evidence_view.setPlainText("")
        self.monitor_view.setPlainText("")
        self.append_monitor_text("[monitor] Run started.\n")
        self.tabs.setCurrentWidget(self.monitor_view)
        self.set_status_message("Queued worker thread...")

        self.worker = SimulationWorker(
            company_name=company_name,
            event=event,
            mode=mode,
            language=language,
            bypass_cache=self.bypass_cache_checkbox.isChecked(),
            default_model=self.fast_model_combo.currentText().strip(),
            high_quality_model=self.high_quality_model_combo.currentText().strip(),
            web_search_tool="web_search_preview" if self.web_search_checkbox.isChecked() else "",
            timeout_seconds=self.timeout_spinbox.value(),
            stream_api_output=self.stream_monitor_checkbox.isChecked(),
        )
        self.worker.status.connect(self.set_status_message)
        self.worker.monitor.connect(self.append_monitor_text)
        self.worker.finished.connect(self.on_simulation_finished)
        self.worker.failed.connect(self.on_simulation_failed)
        self.worker.canceled.connect(self.on_simulation_canceled)
        self.append_monitor_text("[thread] Python background thread launching.\n")
        self.set_status_message("Launching background worker...")
        self.worker_thread = threading.Thread(
            target=self.worker.run,
            name="corporate-persona-simulation",
            daemon=True,
        )
        self.worker_thread.start()
        self.append_monitor_text(f"[thread] Background thread alive={self.worker_thread.is_alive()}.\n")

    @Slot(object)
    def on_simulation_finished(self, result: SimulationRunResult) -> None:
        self.current_result = result
        self.markdown_view.setPlainText(result.markdown_report)
        self.prompt_view.setPlainText(
            json.dumps(model_to_dict(result.context_bundle), ensure_ascii=False, indent=2)
        )
        self.json_view.setPlainText(
            json.dumps(
                {
                    "context_bundle": model_to_dict(result.context_bundle),
                    "prompt_bundle": model_to_dict(result.prompt_bundle),
                    "simulation": model_to_dict(result.simulation),
                    "evidence_quality": model_to_dict(result.evidence_quality),
                    "cache_hit": result.cache_hit,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        self.evidence_view.setPlainText(self._format_evidence(result))
        self.append_monitor_text("\n[monitor] Run complete.\n")
        self.status_label.setText("Complete (cache hit)" if result.cache_hit else "Complete")
        self._set_running(False)
        self._set_save_buttons_enabled(True)

    @Slot(str)
    def on_simulation_failed(self, message: str) -> None:
        self.last_status_message = "Failed"
        self.status_label.setText("Failed")
        self.append_monitor_text(f"\n[monitor] Run failed: {message}\n")
        self._set_running(False)
        QMessageBox.critical(self, "Simulation failed", message)

    @Slot(str)
    def on_simulation_canceled(self, message: str) -> None:
        self.last_status_message = "Stopped"
        self.status_label.setText("Stopped")
        self.append_monitor_text(f"\n[monitor] Run stopped: {message}\n")
        self._set_running(False)

    @Slot()
    def save_markdown(self) -> None:
        if not self.current_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Markdown", "", "Markdown Files (*.md)")
        if path:
            AppController().save_markdown(self.current_result, Path(path))
            self.status_label.setText(f"Saved Markdown: {path}")

    @Slot()
    def save_prompt(self) -> None:
        if not self.current_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save Context Bundle", "", "JSON Files (*.json)")
        if path:
            AppController().save_prompt_bundle(self.current_result, Path(path))
            self.status_label.setText(f"Saved Context: {path}")

    @Slot()
    def save_json(self) -> None:
        if not self.current_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save JSON", "", "JSON Files (*.json)")
        if path:
            AppController().save_json(self.current_result, Path(path))
            self.status_label.setText(f"Saved JSON: {path}")

    @Slot()
    def stop_simulation(self) -> None:
        if not self.worker:
            return
        self.stop_button.setDisabled(True)
        self.set_status_message("Stop requested: waiting for current API step...")
        self.append_monitor_text("\n[monitor] Stop button clicked.\n")
        self.worker.cancel()

    def _set_running(self, running: bool) -> None:
        self.run_button.setDisabled(running)
        self.stop_button.setEnabled(running)
        self.company_input.setDisabled(running)
        for button in self.company_buttons:
            button.setDisabled(running)
        self.event_input.setDisabled(running)
        self.fast_mode_radio.setDisabled(running)
        self.high_quality_radio.setDisabled(running)
        self.bypass_cache_checkbox.setDisabled(running)
        self.english_checkbox.setDisabled(running)
        self.web_search_checkbox.setDisabled(running)
        self.stream_monitor_checkbox.setDisabled(running)
        self.fast_model_combo.setDisabled(running)
        self.high_quality_model_combo.setDisabled(running)
        self.timeout_spinbox.setDisabled(running)
        if running:
            self.elapsed_seconds = 0
            self.last_status_message = "Starting..."
            self.status_label.setText("Starting... elapsed 0s")
            self.progress_bar.setVisible(True)
            self.elapsed_timer.start()
        else:
            self.elapsed_timer.stop()
            self.progress_bar.setVisible(False)

    def _set_save_buttons_enabled(self, enabled: bool) -> None:
        self.save_markdown_button.setEnabled(enabled)
        self.save_prompt_button.setEnabled(enabled)
        self.save_json_button.setEnabled(enabled)

    @Slot(str)
    def set_status_message(self, message: str) -> None:
        self.last_status_message = message
        if self.elapsed_timer.isActive():
            self.status_label.setText(f"{message} elapsed {self.elapsed_seconds}s")
        else:
            self.status_label.setText(message)

    @Slot()
    def update_elapsed_status(self) -> None:
        self.elapsed_seconds += 1
        self.status_label.setText(f"{self.last_status_message} elapsed {self.elapsed_seconds}s")

    @Slot()
    def select_company(self, company: str) -> None:
        self.company_input.setText(company)
        for button in self.company_buttons:
            button.setChecked(button.text() == company)

    @Slot(str)
    def append_monitor_text(self, text: str) -> None:
        self.monitor_view.moveCursor(QTextCursor.End)
        self.monitor_view.insertPlainText(text)
        self.monitor_view.moveCursor(QTextCursor.End)

    @staticmethod
    def _format_evidence(result: SimulationRunResult) -> str:
        lines: list[str] = []
        for item in result.context_bundle.evidence_summary:
            lines.extend(
                [
                    f"Claim: {item.claim}",
                    f"Source: {item.source_title}",
                    f"URL: {item.source_url}",
                    f"Relevance: {item.relevance}",
                    "",
                ]
            )
        if result.context_bundle.unknowns:
            lines.append("Unknowns")
            lines.extend(f"- {item}" for item in result.context_bundle.unknowns)
        return "\n".join(lines).strip() or "No evidence summary was returned."
