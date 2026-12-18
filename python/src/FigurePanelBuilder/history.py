"""Undo completed figure edits and keep per-window crash drafts."""
from collections import deque
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from PySide6 import QtWidgets as W
from PySide6.QtCore import QTimer, QStandardPaths
from PySide6.QtGui import QKeySequence

from .projects import save_project_file


def draft_dir():
    return Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)) / "FigurePanelBuilder" / "Recovery"


def content(state):
    # Switching pages, selecting a group or opening the inspector is navigation.
    return {k:v for k,v in state.items() if k not in ("step", "group", "inspect")}


class History:
    def build_history(self):
        menu = self.edit_menu = W.QMenu(self)
        self.edit_button = W.QPushButton("Edit")
        self.edit_button.setMenu(menu)
        self.undo_action = menu.addAction("Undo")
        self.redo_action = menu.addAction("Redo")
        for action, shortcut, delta in ((self.undo_action, QKeySequence.Undo, -1),
                                        (self.redo_action, QKeySequence.Redo, 1)):
            action.setShortcuts(shortcut)
            self.addAction(action)
            action.triggered.connect(lambda checked=False, step=delta: self.history_step(step))
        menu.addAction("Reset label and annotation positions", self.reset_positions)
        menu.addAction("View Python code…", self.show_python)
        self.recover_menu = menu.addMenu("Recover draft")
        menu.aboutToShow.connect(self.list_drafts)
        self.draft_timer = QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.timeout.connect(self.save_draft)
        self.draft_path = None
        self.reset_history()

    def show_python(self):
        from .replay import python_code
        if self.job or self.result is None or not self.result.selected:
            self.error("Finish choosing images and wait for the preview before copying code.")
            return
        try:
            code = python_code(self.project_state(),self.result)
        except OSError as exc:
            self.error(exc)
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Python for this figure")
        dialog.resize(740,540)
        layout = W.QVBoxLayout(dialog)
        layout.addWidget(W.QLabel("Recreate the current picks, measurements and figure. Review file paths before sharing."))
        text = W.QPlainTextEdit(code)
        text.setReadOnly(True)
        layout.addWidget(text)
        copy = W.QPushButton("Copy Python code")
        copy.clicked.connect(lambda: W.QApplication.clipboard().setText(code))
        layout.addWidget(copy)
        dialog.show()
        self.code_dialog = dialog

    def reset_history(self):
        self.draft_timer.stop()
        self.history = deque(maxlen=40)
        self.history_index = -1
        self.update_actions()

    def update_actions(self):
        self.undo_action.setEnabled(self.history_index > 0)
        self.redo_action.setEnabled(self.history_index + 1 < len(self.history))

    def record_history(self):
        if self.result is None or self.dragging_limits() or self.load_failed:
            return
        state = self.project_state()
        if self.history and content(state) == content(self.history[self.history_index]):
            return
        while len(self.history) > self.history_index+1:
            self.history.pop()
        self.history.append(deepcopy(state))
        self.history_index = len(self.history)-1
        self.update_actions()
        if self.history_index > 0:
            self.draft_timer.start(700)

    def history_step(self, delta):
        target = self.history_index + delta
        if not 0 <= target < len(self.history) or self.job or self.load_failed:
            return
        state = deepcopy(self.history[target])
        self.debounce.stop()
        self.updating = True
        try:
            self.stat_source.setCurrentIndex(0)
            self.stat_file.clear()
            self.apply_controls(state)
            self.history_index = target
            self.update_actions()
            self.go(state["step"] if not state["manual"] else self.pages.currentIndex())
        finally:
            self.updating = False
        self.changed()
        self.draft_timer.start(700)

    def save_draft(self):
        if not self.history:
            return
        folder = draft_dir()
        path = folder / (uuid4().hex + ".fpb.json")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            save_project_file(path, deepcopy(self.history[self.history_index]))
            previous, self.draft_path = self.draft_path, path
            if previous is not None:
                previous.unlink(missing_ok=True)
        except (ValueError, TypeError, OSError) as exc:
            self.status.setText(f"Could not update recovery draft. {exc}")

    def discard_draft(self):
        self.draft_timer.stop()
        if self.draft_path is not None:
            try:
                self.draft_path.unlink(missing_ok=True)
            except OSError as exc:
                self.status.setText(f"Recovery draft retained. {exc}")
            self.draft_path = None

    def list_drafts(self):
        from datetime import datetime
        from .projects import read_project
        menu = self.recover_menu
        menu.clear()
        for path in draft_dir().glob("*.fpb.json"):
            try:
                state = read_project(path)
                stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d %b %H:%M")
                label = state.get("figure_name") or Path(state["source"]).name or state["source_type"]
                action = menu.addAction(f"{label}  ·  {stamp}")
                action.triggered.connect(lambda checked=False, p=path: self.open_project_path(p))
            except (ValueError, OSError, KeyError):
                continue
        if not menu.actions():
            menu.addAction("No recovery drafts").setEnabled(False)
