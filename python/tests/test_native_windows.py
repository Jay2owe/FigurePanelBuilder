"""Drive real Win32 editor windows without presenting them on the working desktop."""
import os
from pathlib import Path
import subprocess
import sys
import uuid

import pytest


@pytest.mark.skipif(sys.platform!="win32" or not os.environ.get("FPB_CAPTURE"),
                    reason="Requires Windows and a capture directory")
def test_native_project_windows(tmp_path):
    pytest.importorskip("win32event")
    import win32event
    import win32process as process
    import win32service
    import FigurePanelBuilder
    root=Path(FigurePanelBuilder.__file__).resolve().parents[1]
    name="FigureTest"+uuid.uuid4().hex
    startup=process.STARTUPINFO()
    startup.lpDesktop=name
    desktop=win32service.CreateDesktop(name,0,0x1ff,None)
    log=Path(os.environ["FPB_CAPTURE"])/"native-windows.txt"
    args=[sys.executable,"-I",Path(__file__).resolve(),name,root,tmp_path,log]
    try:
        child,thread,_,_=process.CreateProcess(None,subprocess.list2cmdline(args),None,None,False,
            subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,None,None,startup)
        thread.Close()
        try:
            if win32event.WaitForSingleObject(child,60000)==258:
                process.TerminateProcess(child,1)
                pytest.fail("Private Windows session timed out: "+log.read_text("utf8"))
            assert process.GetExitCodeProcess(child)==0,log.read_text("utf8")
        finally:
            child.Close()
    finally:
        desktop.CloseDesktop()


def test_position_at_monitor_edges():
    from FigurePanelBuilder.desktop import window_position
    from PySide6.QtCore import QRect
    for screen in (QRect(-1920,-200,1920,1040),QRect(0,0,1536,816),QRect(1536,120,960,660)):
        frame=QRect(0,0,min(screen.width()-20,1240),min(screen.height()-30,771))
        for old in (screen.topLeft(),screen.bottomRight(),screen.center()):
            previous=QRect(old,frame.size())
            point=window_position(screen,frame,previous)
            moved=QRect(frame)
            moved.moveTo(*point)
            assert screen.contains(moved)
            assert moved.topLeft()!=previous.topLeft()


def test_virtual_screens(tmp_path):
    import json
    import FigurePanelBuilder
    root=Path(FigurePanelBuilder.__file__).resolve().parents[1]
    config=tmp_path/"screens.json"
    config.write_text(json.dumps({"screens":[
        dict(name="Main",x=0,y=0,width=1536,height=816),
        dict(name="Left",x=-1280,y=-100,width=1280,height=900)]}),encoding="utf8")
    args=[sys.executable,"-I",Path(__file__).resolve(),"virtual",root,tmp_path]
    result=subprocess.run(args,cwd=tmp_path,capture_output=True,text=True,timeout=55,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    print(result.stdout)
    assert result.returncode==0,result.stderr[-1600:]


def virtual():
    sys.path[:0]=[sys.argv[2],str(Path(__file__).parent)]
    from test_desktop import ready,open_another
    os.environ["QT_QPA_PLATFORM"]="offscreen:configfile=screens.json"
    import FigurePanelBuilder as fpb
    from PySide6 import QtWidgets as W
    from PySide6.QtTest import QTest
    app=W.QApplication(["FigurePanelBuilder"])
    print("Qt monitors",[s.geometry() for s in app.screens()])
    left,main=sorted(app.screens(),key=lambda s:s.geometry().x())
    path=Path(sys.argv[3])/"Stored.fpb.json"
    W.QFileDialog.getSaveFileName=lambda *args:(str(path),"")
    W.QFileDialog.getOpenFileName=lambda *args:(str(path),"")
    editor=fpb.launch()
    ready(editor)
    editor.steps[3].click()
    ready(editor)
    editor.save_project_button.click()
    ready(editor)
    for screen in (left,main):
        editor.setScreen(screen)
        editor.move(screen.availableGeometry().topLeft())
        QTest.qWait(100)
        assert editor.screen()==screen
        other=open_another(editor,keep=True)
        QTest.qWait(100)
        print(screen.name(),editor.frameGeometry(),other.frameGeometry())
        assert other.screen()==screen
        assert screen.availableGeometry().contains(other.frameGeometry())
        assert other.pages.currentIndex()==3 and other.layout_image is not None
        assert editor.frameGeometry().topLeft()!=other.frameGeometry().topLeft()
        other.close()
    editor.close()


def exercise():
    import win32api
    import win32service
    import win32gui
    import win32con
    desk=win32service.GetThreadDesktop(win32api.GetCurrentThreadId())
    assert win32service.GetUserObjectInformation(desk,2)==sys.argv[1]
    assert sys.argv[1].startswith("FigureTest")
    sys.path[:0]=[sys.argv[2],str(Path(__file__).parent)]
    from test_desktop import ready,open_another
    os.environ["QT_QPA_PLATFORM"]="windows"
    import FigurePanelBuilder as fpb
    from FigurePanelBuilder.desktop import _windows
    from PySide6 import QtWidgets as W,QtCore as Q
    from PySide6.QtTest import QTest
    app=W.QApplication(["FigurePanelBuilder"])
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    assert app.platformName()=="windows"
    out=Path(os.environ["FPB_CAPTURE"])
    print("Screens",[s.availableGeometry() for s in app.screens()])
    project=Path(sys.argv[3])/"Native.fpb.json"
    W.QFileDialog.getSaveFileName=lambda *args:(str(project),"")
    W.QFileDialog.getOpenFileName=lambda *args:(str(project),"")
    original=fpb.launch()
    ready(original)
    def click(button,point=None):
        window=button.window()
        pos=button.mapTo(window,point if point is not None else button.rect().center())
        hit=window.childAt(pos)
        assert hit is button or button.isAncestorOf(hit),(button,hit,pos)
        ratio=window.devicePixelRatioF()
        packed=win32api.MAKELONG(round(pos.x()*ratio),round(pos.y()*ratio))
        handle=int(window.winId())
        # Wait for the intended control to receive the posted input. A fixed
        # delay can expire while Windows is still servicing another paint.
        from PySide6.QtTest import QSignalSpy
        tab=isinstance(button,W.QTabBar)
        spy=QSignalSpy(button.tabBarClicked if tab else button.clicked)
        target=button.tabAt(point) if tab else button.text()
        win32gui.PostMessage(handle,win32con.WM_LBUTTONDOWN,win32con.MK_LBUTTON,packed)
        win32gui.PostMessage(handle,win32con.WM_LBUTTONUP,0,packed)
        for _ in range(100):
            QTest.qWait(20)
            if spy.count():
                break
        assert spy.count()==1,(target,hit,button.isEnabled(),window.windowTitle())
        if tab:
            assert spy.at(0)==[target] and button.currentIndex()==target,(target,spy.at(0),button.currentIndex())
        QTest.qWait(50)
    import tifffile
    folder=project.parent/"Practice fields"
    folder.mkdir()
    for name,planes in fpb.demo(seed=19).items():
        tifffile.imwrite(folder/f"{name}.tif",planes,metadata={"axes":"CYX"},photometric="minisblack")
    W.QFileDialog.getExistingDirectory=lambda *args:str(folder)
    click(next(b for b in original.findChildren(W.QPushButton) if b.text()=="Browse" and b.isVisible()))
    ready(original)
    assert original.source==folder and len(original.base.images)==6,original.status.text()
    class Paints(Q.QObject):
        def eventFilter(self,obj,event):
            if event.type()==Q.QEvent.Paint:
                painted.add(obj)
            return False
    painted=set()
    observer=Paints(original)
    surfaces=[original.meta.viewport(),original.channels.viewport(),original.grid.viewport(),
              original.preview.viewport(),original.proof]
    for surface in surfaces:
        surface.installEventFilter(observer)
    click(original.inspect)
    assert original.inspect.isChecked()
    shots=[]
    for index in (1,0,1,0):
        painted.clear()
        click(original.steps[index])
        ready(original)
        QTest.qWait(50)
        assert original.pages.currentIndex()==original.displayed_page==index
        assert original.preview.viewport() in painted and surfaces[index] in painted
        assert original.pages.isVisible() and original.preview.isVisible()
        assert original.split.indexOf(original.pages)==0
        assert original.split.indexOf(original.inspector)==1
        assert len(original.preview.areas)==(6 if index else 0)
        shots.append(original.preview.scene().items()[0].pixmap().toImage())
        assert original.grab().save(str(out/f"native-inspect-{index+1}.png"))
    assert shots[0]!=shots[1] and shots[:2]==shots[2:]
    click(original.inspect)
    assert not original.inspect.isChecked()
    left=[]
    click(original.steps[1])
    ready(original)
    for index in (0,1,2,3,4,3):
        painted.clear()
        click(original.steps[index])
        ready(original)
        QTest.qWait(50)
        assert original.pages.currentIndex()==original.displayed_page==index,original.status.text()
        assert [s.isChecked() for s in original.steps]==[i==index for i in range(5)]
        assert [s.isVisible() for s in surfaces]==[i==index for i in range(5)]
        # Grabbing a widget can force a paint. Require a real paint first.
        assert surfaces[index] in painted,("Page did not repaint",index)
        if index==2:
            before=list(original.cards.names)
            painted.clear()
            click(original.tabs,original.tabs.tabRect(1).center())
            ready(original)
            assert original.visible_group.text()==original.tabs.tabText(1)
            assert original.grid.viewport() in painted
            assert len(original.cards.names)==3 and set(before).isdisjoint(original.cards.names)
            assert original.grab().save(str(out/"native-second-group.png"))
        if index==3:
            tabs=original.row_tabs.tabBar()
            full=original.size()
            for size in (full,Q.QSize(895,615),full):
                original.resize(size)
                QTest.qWait(60)
                click(tabs,tabs.tabRect(1).center())
                assert original.rows.isVisible() and not original.group_list.isVisible()
                assert original.rows.rowCount()==2
                if size.width()==895:
                    assert original.grab().save(str(out/"native-layout-rows.png"))
                click(tabs,tabs.tabRect(0).center())
                assert not original.rows.isVisible() and original.group_list.isVisible(),(
                    tabs.currentIndex(),original.row_tabs.currentIndex(),original.row_tabs.currentWidget())
        if index==4:
            assert not original.proof.pixmap().isNull()
        # Layout puts the preview beside the stacked pages. Capture the
        # entire splitter so the same area is compared on all five steps.
        assert original.preview.isVisible()==(index==3)
        shot=original.pages.parentWidget().grab()
        assert shot.save(str(out/f"native-step-{index+1}.png"))
        left.append(shot.copy(0,0,shot.width()//2,shot.height()).toImage())
    assert len({(image.width(),image.height()) for image in left})==1
    assert all(a!=b for i,a in enumerate(left[:5]) for b in left[:i])
    assert original.result is not None and original.layout_image is not None
    for surface in surfaces:
        surface.removeEventFilter(observer)
    click(original.save_project_button)
    ready(original)
    original.rows.item(0,1).setText("Unsaved")
    ready(original)
    other=open_another(original,keep=True)
    QTest.qWait(400)
    for editor in (original,other):
        print(editor.windowTitle(),editor.frameGeometry(),editor.isActiveWindow())
        assert editor.screen().availableGeometry().contains(editor.frameGeometry())
    assert original.screen()==other.screen()
    assert other.frameGeometry().topLeft()!=original.frameGeometry().topLeft()
    assert other.windowTitle()==original.windowTitle()+" (2)"
    assert other.isActiveWindow()
    click(other.steps[1])
    ready(other)
    assert original.rows.item(0,1).text()=="Unsaved"
    assert other.pages.currentIndex()==1 and original.pages.currentIndex()==3
    for editor,label in [(original,"layout"),(other,"channels")]:
        assert editor.grab().save(str(out/f"windows-{label}.png"))
    def close_native(window,choice):
        answered=[]
        def answer():
            dialog=app.activeModalWidget()
            if not isinstance(dialog,W.QMessageBox):
                return
            answered.append(dialog.windowTitle())
            dialog.grab().save(str(out/"windows-confirm.png"))
            dialog.button(choice).click()
        timer=Q.QTimer()
        timer.timeout.connect(answer)
        timer.start(100)
        win32gui.PostMessage(int(window.winId()),win32con.WM_CLOSE,0,0)
        QTest.qWait(350)
        timer.stop()
        assert answered==["Close FigurePanelBuilder?"]
    close_native(other,W.QMessageBox.Cancel)
    assert other.isVisible() and original.isVisible()
    close_native(other,W.QMessageBox.Close)
    assert _windows=={original}
    for delay in range(21):
        if original.isActiveWindow():
            break
        QTest.qWait(50)
    print("After closing",original.isActiveWindow(),"extra wait",delay*50,"active",app.activeWindow(),
          "foreground",win32gui.GetForegroundWindow(),"original",int(original.winId()))
    assert original.isActiveWindow()
    click(original.steps[4])
    ready(original)
    assert original.pages.currentIndex()==4
    close_native(original,W.QMessageBox.Close)
    assert not _windows


if __name__=="__main__":
    if sys.argv[1]=="virtual":
        virtual()
        sys.exit(0)
    import traceback
    with open(sys.argv[4],"w",encoding="utf8",buffering=1) as stream:
        sys.stdout=sys.stderr=stream
        try:
            exercise()
        except BaseException:
            traceback.print_exc()
            sys.exit(1)
