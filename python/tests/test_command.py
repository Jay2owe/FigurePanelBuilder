"""Smoke-test the real module command with an offscreen Qt event loop."""
import os
from pathlib import Path
import subprocess
import sys

def test_desktop_command(tmp_path):
    # A startup probe closes the application after the production event loop
    # paints a populated preview. No test-only switches in the package.
    (tmp_path/"sitecustomize.py").write_text("""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import os
_original = QApplication.exec

def watched_exec():
    def inspect():
        for win in QApplication.topLevelWidgets():
            if getattr(win, 'result', None) is not None and hasattr(win, 'preview'):
                if win.isVisible() and win.preview.scene().items() and len(win.result.selected)==2:
                    print("PREVIEW READY", flush=True)
                    win.close()
                    return
        QTimer.singleShot(50, inspect)
    QTimer.singleShot(50, inspect)
    return _original()
QApplication.exec = staticmethod(watched_exec)
""",encoding="utf8")
    import FigurePanelBuilder as fpb
    env=dict(os.environ,QT_QPA_PLATFORM="offscreen",
             PYTHONPATH=os.pathsep.join([str(tmp_path),str(Path(fpb.__file__).parents[1])]))
    p=subprocess.run([sys.executable,"-m","FigurePanelBuilder"],cwd=tmp_path,env=env,
                     capture_output=True,text=True,timeout=45,
                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert p.returncode==0 and "PREVIEW READY" in p.stdout, p.stderr
