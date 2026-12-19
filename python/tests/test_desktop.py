"""Test both launch routes and the real Qt controls without opening windows."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"

import json
from pathlib import Path
import runpy
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PIL import Image
import numpy as np
import tifffile
import FigurePanelBuilder as fpb


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication(["tests"])
    instance.setStyle("Fusion")
    if os.name == "nt":
        from PySide6.QtGui import QFontDatabase, QFont, QFontMetrics
        for file in ("segoeui.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/file))
        instance.setFont(QFont("Segoe UI", 10))
        assert QFontMetrics(instance.font()).inFont('W')
    yield instance
    for w in instance.topLevelWidgets():
        w.close()


def ready(w):
    limit = time.monotonic() + 15
    while w.job or w.debounce.isActive():
        QApplication.processEvents()
        time.sleep(.01)
        assert time.monotonic()<limit, w.status.text()
    QApplication.processEvents()


def open_another(w,button=None,*,keep=False):
    from FigurePanelBuilder.desktop import _windows
    from PySide6.QtTest import QTest
    original=w.base
    existing=_windows.copy()
    QTest.mouseClick(button if button is not None else w.open_project_button,Qt.LeftButton)
    ready(w)
    assert w.isVisible() and w.base is original
    opened=_windows-existing
    assert len(opened)==1,w.status.text()
    other=opened.pop()
    ready(other)
    assert other.isVisible() and other.parent() is None
    if not keep:
        w.close()
        assert other.isVisible()
    return other


@pytest.mark.parametrize("close_original",[True,False])
def test_two_independent_windows(app,tmp_path,monkeypatch,close_original):
    from PySide6.QtWidgets import QFileDialog
    from FigurePanelBuilder.desktop import _windows
    project=tmp_path/"Saved layout.fpb.json"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(project),""))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
    w=fpb.launch()
    other=None
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        w.width_px.setValue(210)
        ready(w)
        w.save_project_button.click()
        ready(w)
        assert project.exists(),w.status.text()
        w.width_px.setValue(284)
        w.rows.item(0,1).setText("Unsaved")
        ready(w)
        before=np.asarray(w.layout_image).copy()
        other=open_another(w,keep=True)
        assert other.width_px.value()==210 and w.width_px.value()==284
        assert other.rows.item(0,1).text()!="Unsaved"
        assert project.name in other.windowTitle() and project.name in w.windowTitle()
        from PySide6.QtWidgets import QMessageBox
        monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.Cancel)
        other.cancel_button.click()
        assert other.isVisible() and w.isVisible()
        assert w.pages.currentIndex()==other.pages.currentIndex()==3
        other.steps[1].click()
        ready(other)
        other.channels.cellWidget(0,0).setText("Comparison")
        ready(other)
        assert w.channels.cellWidget(0,0).text()=="Nuclei"
        assert w.rows.item(0,1).text()=="Unsaved"
        assert np.array_equal(before,np.asarray(w.layout_image))
        if os.getenv("FPB_CAPTURE"):
            for window,name in [(w,"original-layout"),(other,"reopened-channels")]:
                assert window.grab().save(str(Path(os.environ["FPB_CAPTURE"])/(name+".png")))
        closed,live=(w,other) if close_original else (other,w)
        closed.close()
        assert closed not in _windows and live in _windows and live.isVisible()
        live.steps[4].click()
        ready(live)
        assert live.pages.currentIndex()==4 and live.result is not None
        assert live.width_px.value()==(210 if close_original else 284)
    finally:
        if other is not None and other.isVisible():
            other.close()
        if w.isVisible():
            w.close()


def capture(w, page):
    if not os.environ.get("FPB_CAPTURE"):
        return
    w.steps[page].click()
    ready(w)
    for width, height in [(1240,790),(895,615)]:
        w.resize(width,height)
        QApplication.processEvents()
        QApplication.processEvents()
        if page==4:
            assert not w.pages.widget(4).verticalScrollBar().maximum()
        name = Path(os.environ["FPB_CAPTURE"])/f"step{page+1}-{width}.png"
        assert w.grab().save(str(name))
    w.resize(1240,790)



@pytest.mark.skipif(not os.getenv("FPB_PLUGIN"),reason="Compare to the released Java plugin")
def test_rectangular_cell(app,tmp_path):
    import subprocess
    from FigurePanelBuilder.layout import compose
    source=tmp_path/"Cell.java"
    source.write_text("""
import fpb.figure.*;
import java.io.File;
import java.util.Collections;
public class Cell {
    public static void main(String[] args) throws Exception {
        for(int width : new int[]{160,100}) {
            int height=260-width;
            File file=new File(width+".png");
            PanelRecord record=new PanelRecord(file,"G","S","1","A","A",1,width,height,1,1,null);
            PanelConfig config=PanelConfig.builder().marginPx(6).cellSizePx(220)
                .groupHeaderVisible(false).rowLabelVisible(false).channelHeaderVisible(false)
                .annotateOverviewPanel(false).build();
            PanelWriter.WriteReport report=new PanelWriter.WriteReport();
            java.awt.image.BufferedImage out=PanelWriter.renderOverviewPanel(
                Collections.singletonList(record),config,report,1);
            java.awt.Rectangle box=report.imageBoxes().get(0).bounds();
            System.out.printf("%d %d %d %d %d %d%n",out.getWidth(),out.getHeight(),
                box.x,box.y,box.x+box.width,box.y+box.height);
        }
    }
}
""","utf8")
    for width in (160,100):
        Image.new("RGB",(width,260-width),"red").save(tmp_path/f"{width}.png")
    cp=os.pathsep.join([os.environ["FPB_PLUGIN"],os.environ["FPB_IMAGEJ_JAR"]])
    text=subprocess.check_output(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2",
        "-Xmx256m","-cp",cp,str(source)],cwd=tmp_path,text=True,timeout=30,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    w=fpb.launch({"G_S_1":np.arange(16000,dtype=np.uint16).reshape(1,100,160)})
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        w.show_bar.setChecked(False)
        for key in ("groups","subjects","channels"):
            w.fields[key].setChecked(False)
        w.fields["mode"].setCurrentIndex(0)
        ready(w)
        for i,line in enumerate(text.strip().splitlines()):
            cw,ch,x,y,r,b=map(int,line.split())
            assert w.layout_image.size==(cw,ch)
            assert w.preview.panels[0][1]==(x,y,r,b)
            args=dict(w.options)
            args["width"]=args.pop("panel_width")
            canvas,svg,panels,layout=compose(w.result,**args,scale=2)
            assert canvas.size==(2*cw,2*ch)
            np.testing.assert_array_equal(np.asarray(w.browser.layout_pixels),np.asarray(canvas))
            assert f'<image x="{x}" y="{y}" width="{r-x}" height="{b-y}"' in svg
            assert canvas.getpixel((14,14))==(0,0,0)
            assert layout["panel_width"]==220 and panels[0][0].size==((160,100),(100,160))[i]
            if os.getenv("FPB_CAPTURE"):
                assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/f"cell-{i}.png"))
            if not i:
                from PySide6.QtTest import QTest
                from PySide6.QtWidgets import QPushButton
                from PySide6.QtCore import QPointF
                view=w.preview
                QTest.mouseMove(view.viewport(),view.mapFromScene(QPointF((x+r)/2,(y+b)/2)))
                QApplication.processEvents()
                QTest.mouseClick(view.turns.findChildren(QPushButton)[1],Qt.LeftButton)
                ready(w)
        assert i==1
    finally:
        w.close()


def test_layout_hover_turns_all_channels_and_exports(app,tmp_path):
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtTest import QTest
    w = fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        view = w.preview
        name,(x,y,right,bottom) = view.panels[1]
        original = w.result.images[name].copy()
        center = view.mapFromScene(QPointF((x+right)/2,(y+bottom)/2))
        QTest.mouseMove(view.viewport(),center)
        QApplication.processEvents()
        assert view.turns.isVisible() and view.hovered_name==name
        tools = view.turns.findChildren(QPushButton)
        assert len(tools)==4
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"layout-hover.png"))
        QTest.mouseClick(tools[1],Qt.LeftButton)
        ready(w)
        assert np.array_equal(w.result.images[name],np.rot90(original,-1,axes=(-2,-1)))
        assert not view.turns.isVisible()
        w.steps[4].click()
        ready(w)
        assert not view.panels
        w.destination.setText(str(tmp_path/"turned"))
        w.inline_build.click()
        ready(w)
        settings = json.loads((tmp_path/"turned"/"settings.json").read_text())
        assert settings["orientations"][name]=="rotate-right"
        assert np.array_equal(Image.open(tmp_path/"turned"/"figure.png"),w.result.render(**w.options))
    finally:
        w.close()


def test_annotation_output_and_length(app,tmp_path):
    from xml.etree import ElementTree
    from FigurePanelBuilder.layout import format_length
    assert format_length(10.)=="10"
    assert format_length(.000000125)=="0.000000125"
    w=fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        w.fields["mode"].setCurrentText("Custom")
        w.fields["custom"].setText("View {output}")
        w.length_menu.setEditText("12.3456789")
        ready(w)
        assert w.result is not None,w.status.text()
        assert w.length.width()>=w.length.fontMetrics().horizontalAdvance(w.length.text())+6
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"annotation-output.png"))
        w.steps[4].click()
        ready(w)
        output=tmp_path/"annotations"
        w.destination.setText(str(output))
        w.build_button.click()
        ready(w)
        assert w.open_output.isEnabled(),w.status.text()
        svg=ElementTree.parse(output/"figure.svg")
        labels=[node.text for node in svg.iter() if node.tag.endswith("}text")]
        for title in ("Nuclei","Signal","Merge"):
            assert labels.count("View "+title)==2
        assert labels.count("12.3456789 um")==6
        methods=(output/"Supporting files"/"methods.txt").read_text("utf8")
        assert "Scale bar  12.3456789 micrometres" in methods
    finally:
        w.close()


def test_preview_budget():
    from FigurePanelBuilder.layout import preview_scale
    assert preview_scale(2000,2000)==2
    assert preview_scale(2001,2000)==1


def test_layout_pointer_zoom_and_scale_menu(app):
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtCore import QPoint, QPointF
    w=fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        assert w.pages.currentIndex()==3
        assert "Drag to pan" in w.status.text()
        w.show_bar.setChecked(True)
        w.length_menu.setCurrentText("25")
        ready(w)
        assert w.options["scale_bar_um"]==25
        w.length_menu.setEditText("12.5")
        ready(w)
        assert w.options["scale_bar_um"]==12.5
        w.show_bar.setChecked(False)
        ready(w)
        assert not w.length_menu.isEnabled()
        w.show_bar.setChecked(True)
        ready(w)
        capture(w,3)
        # Screen size and screenshot output must not determine which layout we test.
        w.resize(895,615)
        app.processEvents()
        assert w.preview.width() > .50*w.width()
        w.resize(1240,790)
        app.processEvents()
        view=w.preview
        pixmap=view.scene().items()[0].pixmap()
        width,height=w.layout_image.size
        assert pixmap.devicePixelRatio()==2
        assert (pixmap.width(),pixmap.height())==(width*2,height*2)
        assert (view.sceneRect().width(),view.sceneRect().height())==(width,height)
        assert f"{width} × {height} px" in w.summary.text()
        assert "2× preview" in w.summary.text()
        assert view.width()>.60*w.width()
        view.zoom_box.setCurrentText("200%")
        app.processEvents()
        assert view.transform().m11()==2
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"layout-zoom.png"))
        pos=QPoint(145,120)
        before=view.mapToScene(pos)
        event=QWheelEvent(QPointF(pos),QPointF(view.viewport().mapToGlobal(pos)),
                           QPoint(),QPoint(0,120),Qt.NoButton,Qt.ControlModifier,
                           Qt.NoScrollPhase,False)
        app.sendEvent(view.viewport(),event)
        app.processEvents()
        assert view.factor==2.24
        assert (view.mapToScene(pos)-before).manhattanLength()<1
    finally:
        w.close()


def test_preview_follows_real_clicks(app):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QPointF

    w = fpb.launch()

    def pixels():
        ready(w)
        assert w.result is not None, w.status.text()
        if w.pages.currentIndex()==2:
            return bytes(w.grid.grab().toImage().bits().tobytes()) if False else w.grid.grab().toImage().copy().sizeInBytes().to_bytes(8,'little') + bytes(w.grid.grab().toImage().constBits())
        pixmap = w.preview.scene().items()[0].pixmap()
        image = pixmap.toImage()
        return bytes(image.constBits())

    def click_row(widget, row):
        QTest.mouseClick(widget.viewport(), Qt.LeftButton,
                         pos=widget.visualItemRect(widget.item(row,0)).center())

    def click_tile(index):
        _, (x, y, r, b) = w.preview.areas[index]
        center = w.preview.mapFromScene(QPointF((x+r)/2, (y+b)/2))
        QTest.mouseClick(w.preview.viewport(), Qt.LeftButton, pos=center)

    try:
        ready(w)
        assert not w.inspector.isVisible()
        w.inspect.click()
        views = [pixels()]
        click_row(w.meta, 1)
        assert pixels() != views[0]
        QTest.mouseClick(w.steps[1], Qt.LeftButton)
        views.append(pixels())
        assert len(w.preview.areas) == 6
        click_row(w.channels, 1)
        assert pixels() != views[1]
        before = pixels()
        values = w.result.measurements.brightest_mean.copy()
        w.sliders[1].setValue(w.sliders[1].value()-80)
        assert pixels() != before
        assert w.result.measurements.brightest_mean.equals(values)
        click_tile(2)
        pixels()
        assert w.pages.currentIndex() == 0 and w.meta.currentRow() == 2
        QTest.mouseClick(w.steps[2], Qt.LeftButton)
        views.append(pixels())
        other_pick = w.result.selected[1]
        QTest.mouseClick(w.grid.viewport(), Qt.LeftButton,
                         pos=w.grid.visualItemRect(w.grid.item(1,0)).center())
        assert pixels() != views[2]
        assert w.result.selected == ['Control_S2', other_pick]
        assert 'Control_S2' in w.result.selected
        QTest.mouseClick(w.tabs,Qt.LeftButton,pos=w.tabs.tabRect(1).center())
        pixels()
        assert len(w.cards.names) == 3
        assert all(n.startswith("Treated") for n in w.cards.names)
        assert w.visible_group.text()=="Treated"
        assert 'Control_S2' in w.result.selected
        assert len(w.plot.points)==12
        profile = w.grid.cellWidget(0,0)
        assert profile.isVisible() and profile.name==w.cards.names[0]
        assert profile.cards.scores["Signal"][profile.name]==w.cards.scores["Signal"][profile.name]
        QTest.mouseClick(w.steps[3], Qt.LeftButton)
        views.append(pixels())
        click_row(w.rows, 1)
        assert pixels() != views[3]
        QTest.mouseClick(w.steps[4], Qt.LeftButton)
        views.append(pixels())
        assert len(set(views)) == 5
        assert not w.preview.areas
    finally:
        w.close()


def test_draft_and_repeat_export(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog,QMessageBox
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QTimer
    root = tmp_path/"Two fields"
    root.mkdir()
    for name,planes in list(fpb.demo().items())[:2]:
        tifffile.imwrite(root/f"{name}.tif",planes,metadata={"axes":"CYX"},photometric="minisblack")
    project = tmp_path/"draft.fpb.json"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(project),""))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
    monkeypatch.setattr(QFileDialog,"getExistingDirectory",lambda *a:str(tmp_path))
    w = fpb.launch(root)
    try:
        ready(w)
        w.steps[2].click()
        ready(w)
        w.mode.setCurrentIndex(2)
        for i in range(w.picks.rowCount()):
            w.picks.item(i,0).setCheckState(Qt.Unchecked)
        ready(w)
        w.save_project_button.click()
        ready(w)
        assert project.exists(),w.status.text()
        assert json.loads(project.read_text())["manual"]==[]
        w.reset_choices()
        ready(w)
        assert w.result.selected
        w=open_another(w)
        assert w.pages.currentIndex()==2 and w.mode.currentIndex()==2
        assert not w.result.selected and not w.current_picks.count()
        w.steps[4].click()
        ready(w)
        assert w.pages.currentIndex()==2
        w.picks.item(0,0).setCheckState(Qt.Checked)
        ready(w)
        w.steps[4].click()
        ready(w)
        w.browse()
        assert Path(w.destination.text())==tmp_path
        w.inline_build.click()
        ready(w)
        first = tmp_path/"Figure Panels"/"Two_fields"
        assert w.output_path==first, w.status.text()
        original = (first/"figure.png").read_bytes()
        second = first.with_name("Two_fields_2")
        for action in (QMessageBox.Cancel,QMessageBox.Ok):
            def respond():
                prompt=app.activeModalWidget()
                if isinstance(prompt,QMessageBox):
                    if os.environ.get("FPB_CAPTURE"):
                        prompt.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"repeat-export.png"))
                    QTest.mouseClick(prompt.button(action),Qt.LeftButton)
            QTimer.singleShot(100,respond)
            w.inline_build.click()
            ready(w)
            assert second.exists()==(action==QMessageBox.Ok)
            assert (first/"figure.png").read_bytes()==original
        assert w.output_path==second and w.open_output.isEnabled()
        assert (second/"figure.png").read_bytes()==original
        from FigurePanelBuilder.sources import inspect_folder
        counts,copies = inspect_folder(tmp_path,True,None)
        assert sum(map(len,counts.values()))==2 and not copies
        w.steps[3].click()
        ready(w)
        w.show_bar.setChecked(True)
        w.length.setText("bad")
        ready(w)
        assert w.result is None
        project = tmp_path/"scale-draft.fpb.json"
        w.save_project_button.click()
        ready(w)
        assert project.exists(),w.status.text()
        w.length.setText("10")
        ready(w)
        w=open_another(w)
        assert w.show_bar.isChecked() and w.length.text()=="bad" and w.result is None
        w.show_bar.setChecked(False)
        ready(w)
        assert w.result is not None
    finally:
        w.close()


def test_wizard(app,tmp_path,monkeypatch):
    w = fpb.launch()
    ready(w)
    assert w.result is not None, w.status.text()
    assert w.result.selected == ["Control_S1","Treated_S2"]
    for page in range(5):
        capture(w,page)
    w.steps[0].click()
    w.meta.item(0,2).setText("Mouse A")
    w.next.click()
    w.channels.item(0,0).setText("DNA")
    w.channels.item(0,1).setText("5")
    w.channels.item(0,2).setText("900")
    w.color(0,"#FF0000")
    ready(w)
    assert w.result.ranges["DNA"] == (5,900)
    assert w.result.measurements.iloc[0].subject == "Mouse A"
    w.steps[2].click()
    w.mode.setCurrentIndex(2)
    ready(w)
    w.picks.item(1,0).setCheckState(Qt.Checked)
    ready(w)
    assert w.result.selected == ["Control_S1","Control_S2","Treated_S2"]
    w.steps[3].click()
    w.rows.selectRow(1)
    w.move_row(-1)
    w.rows.item(0,1).setText("A & B")
    w.width_px.setValue(250)
    w.gap.setValue(15)
    ready(w)
    assert w.result.selected[0]=="Control_S2"
    w.steps[4].click()
    path = tmp_path/"panels"
    w.destination.setText(str(path))
    w.next.click()
    ready(w)
    assert w.output_path==path, w.status.text()
    assert "A &amp; B" in (path/"figure.svg").read_text(encoding="utf8")
    assert json.loads((path/"settings.json").read_text())["row_labels"]["Control_S2"]=="A & B"
    assert np.array_equal(Image.open(path/"figure.png"),w.result.render(**w.options))
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox,"question",lambda *args:QMessageBox.Cancel)
    w.next.click()
    ready(w)
    assert "new output" in w.status.text()
    w.close()


def test_channel_switch_and_name(app,tmp_path,monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog
    path=tmp_path/"channel-state.fpb.json"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(path),""))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    w=fpb.launch()
    try:
        ready(w)
        QTest.mouseClick(w.steps[1],Qt.LeftButton)
        ready(w)
        switch=w.channels.cellWidget(0,4)
        edit=w.channels.cellWidget(1,0)
        assert switch.isVisible() and edit.isVisible()
        w.inspect.click()
        QTest.mouseClick(edit,Qt.LeftButton)
        ready(w)
        assert w.view_title.text()=="Signal across images"
        QTest.keyClick(edit,Qt.Key_A,Qt.ControlModifier)
        QTest.keyClicks(edit,"Marker")
        assert w.channels.item(1,0).text()=="Marker"
        QTest.mouseClick(switch,Qt.LeftButton)
        ready(w)
        assert w.channels.item(0,4).checkState()==Qt.Unchecked
        assert list(w.result.ranges)==["Marker"]
        assert w.view_title.text()=="Marker across images"
        assert w.contrast_title.text()=="Adjust Marker"
        before=[w.channels.item(i,2).text() for i in range(2)]
        w.sliders[1].setValue(w.sliders[1].value()-60)
        ready(w)
        assert w.channels.item(0,2).text()==before[0]
        assert w.channels.item(1,2).text()!=before[1]
        value=w.limit_edits[1]
        assert value.text()==w.channels.item(1,2).text()
        QTest.mouseClick(value,Qt.LeftButton)
        QTest.keyClick(value,Qt.Key_A,Qt.ControlModifier)
        QTest.keyClicks(value,"1280")
        ready(w)
        assert w.result.ranges["Marker"][1]==1280
        last=w.channels.cellWidget(1,4)
        QTest.mouseClick(last,Qt.LeftButton)
        ready(w)
        assert not w.preview.scene().items() and not w.sliders[0].isEnabled()
        QTest.mouseClick(w.steps[2],Qt.LeftButton)
        assert w.pages.currentIndex()==1 and "Enable" in w.status.text()
        QTest.mouseClick(last,Qt.LeftButton)
        ready(w)
        assert w.preview.scene().items() and w.sliders[0].isEnabled()
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"inspect-channel.png"))
        w.inspect.click()
        QTest.mouseClick(w.channels.cellWidget(1,6).layout().itemAt(0).widget(),Qt.LeftButton)
        ready(w)
        assert w.channels.verticalHeader().visualIndex(1)==0
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"channel-order.png"))
        QTest.mouseClick(w.save_project_button,Qt.LeftButton)
        ready(w)
        assert path.exists(),w.status.text()
        QTest.keyClick(switch,Qt.Key_Space)
        ready(w)
        assert list(w.result.ranges)==["Marker","Nuclei"]
        w=open_another(w)
        QTest.mouseClick(w.steps[1],Qt.LeftButton)
        ready(w)
        assert not w.channels.cellWidget(0,4).isChecked()
        assert w.channels.cellWidget(1,0).text()=="Marker"
        assert w.channels.verticalHeader().visualIndex(1)==0
        assert list(w.result.ranges)==["Marker"]
    finally:
        w.close()


@pytest.mark.skipif(not os.getenv("FPB_PLUGIN"),reason="Use Fiji's metadata reader and writer")
def test_exchange_fiji_labels(app,tmp_path,monkeypatch):
    import subprocess
    from PySide6.QtWidgets import QFileDialog,QPushButton
    from PySide6.QtTest import QTest
    from FigurePanelBuilder.metadata_page import read_labels
    source=tmp_path/"Labels.java"
    source.write_text("""
import fpb.meta.*;
import java.io.File;
import java.util.Arrays;
class Labels {
    public static void main(String[] args) throws Exception {
        MetadataRow a=new MetadataRow(new File("sample,1.tif"),"Group, A","001","'first");
        MetadataRow b=new MetadataRow(new File("sample2.tif"),"Group B","002","=2+2");
        MetadataTable table=new MetadataTable(Arrays.asList(a,b));
        if(args.length==0) MetadataTableIO.exportCsv(table,new File("java.csv"));
        else {
            a.setLabels("wrong","wrong","wrong");
            b.setLabels("wrong","wrong","wrong");
            MetadataTableIO.importCsv(table,new File(args[0]));
            if (!"Group, A".equals(a.group)||!"001".equals(a.subject)||!"'first".equals(a.section)
                ||!"Group B".equals(b.group)||!"002".equals(b.subject)||!"=2+2".equals(b.section))
                throw new AssertionError("Changed labels in "+args[0]);
        }
    }
}
""",encoding="utf8")
    def java(*args):
        cp=os.pathsep.join([os.environ["FPB_PLUGIN"],os.environ["FPB_IMAGEJ_JAR"]])
        subprocess.run(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=1",
                        "-Xmx128m","-cp",cp,str(source),*args],cwd=tmp_path,check=True,
                       timeout=30,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    for name in ("sample,1.tif","sample2.tif"):
        offset=5000 if name=="sample2.tif" else 0
        tifffile.imwrite(tmp_path/name,np.arange(4096,dtype=np.uint16).reshape(64,64)+offset)
    java()
    expected=[("Group, A","001","'first",True),("Group B","002","=2+2",True)]
    labels=tmp_path/"java.csv"
    result=fpb.analyze(tmp_path,metadata=labels)
    assert list(result.measurements[["group","subject","section"]].itertuples(index=False,name=None))==[v[:3] for v in expected]
    exported=tmp_path/"python.csv"
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(labels),""))
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(exported),""))
    w=fpb.launch(tmp_path)
    def click(text):
        button=next(b for b in w.pages.currentWidget().findChildren(QPushButton) if b.text()==text)
        QTest.mouseClick(button,Qt.LeftButton)
        ready(w)
    try:
        ready(w)
        click("Import CSV")
        assert [row[1:] for row in w.metadata_rows()]==expected,w.status.text()
        w.meta.item(1,4).setCheckState(Qt.Unchecked)
        ready(w)
        click("Export CSV")
        expected[1]=(*expected[1][:3],False)
        assert read_labels(exported,w.base.images)==expected
        java(str(exported))
        w.steps[4].click()
        ready(w)
        dest=tmp_path/"build"
        w.destination.setText(str(dest))
        QTest.mouseClick(w.next,Qt.LeftButton)
        ready(w)
        metadata=dest/"Supporting files"/"metadata.csv"
        assert metadata.exists(),w.status.text()
        assert read_labels(metadata,w.base.images)==expected
        java(str(metadata))
        replay=fpb.analyze(tmp_path,metadata=metadata)
        assert list(replay.images)==["sample,1.tif"]
        assert replay.ranges==fpb.analyze(tmp_path/"sample,1.tif").ranges
        assert len(w.result.images)==1
    finally:
        w.close()


def test_metadata_version_rules(tmp_path):
    from FigurePanelBuilder.metadata_page import read_labels
    path=tmp_path/"legacy.csv"
    path.write_text("image,group,subject,section,use\na,Control,'001,'A,1\nb,,,,0\n")
    assert read_labels(path,["a","b"])==[("Control","'001","'A",True),("","","",False)]
    path.write_text("File,Group,Subject,Section,FPBMetadataVersion\na,Control,'001,'=B,2\n")
    assert read_labels(path,["a"])==[("Control","'001","=B",True)]


def test_versioned_statistic_and_paths(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from PySide6.QtTest import QTest
    from FigurePanelBuilder.channel_page import read_statistic
    from FigurePanelBuilder.metadata_page import read_labels
    path=tmp_path/"labels.csv"
    names=["a/S1.tif","b/S1.tif","b/S2.tif"]
    header="File,Group,Subject,Section,FPBMetadataVersion,Use,Count\n"
    text=header+"'a\\S1.tif,'G,'001,,3,1,1\n'b/S1.tif,'G,'002,,3,1,18\n'S2.tif,'G,'003,,3,1,19\n"
    path.write_text(text,encoding="utf8")
    assert read_labels(path,names)[0]==("G","001","",True)
    assert read_statistic(path,"Count",names)==dict(zip(names,[1,18,19]))
    folder=tmp_path/"Practice sections"
    for name,planes in zip(names,fpb.demo().values()):
        (folder/name).parent.mkdir(parents=True,exist_ok=True)
        tifffile.imwrite(folder/name,planes,metadata={"axes":"CYX"},photometric="minisblack")
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    w=fpb.launch()
    try:
        ready(w)
        w.recursive.setChecked(True)
        w.load(folder)
        ready(w)
        w.import_metadata()
        ready(w)
        w.steps[1].click()
        ready(w)
        w.stat_source.setCurrentIndex(1)
        QTest.mouseClick(w.stat_load,Qt.LeftButton)
        ready(w)
        assert w.stat_column.count()==1 and w.stat_column.currentText()=="Count"
        QTest.mouseClick(w.steps[2],Qt.LeftButton)
        ready(w)
        assert w.result.selected==["b/S1.tif"],w.status.text()
        assert w.result.measurements.guiding_value.tolist()==[1,1,18,18,19,19]
        assert list(w.plot.scores)==["Count"] and len(w.plot.points)==3
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"csv-guide.png"))
            from zipfile import ZipFile, ZIP_DEFLATED
            with ZipFile(Path(os.environ["FPB_CAPTURE"])/"csv-guide.zip","w",compression=ZIP_DEFLATED) as archive:
                archive.write(path,"labels.csv")
                for name in names:
                    archive.write(folder/name,"Practice sections/"+name)
        w.steps[4].click()
        ready(w)
        folder=tmp_path/"guided"
        w.destination.setText(str(folder))
        QTest.mouseClick(w.next,Qt.LeftButton)
        ready(w)
        import pandas as pd
        table=pd.read_csv(folder/"Supporting files"/"group_quantification.csv")
        assert table.ChannelName.tolist()==["Count"]*3
        assert table.SectionValue.tolist()==[1,18,19]
        assert table.GroupN.tolist()==[3,3,3]
    finally:
        w.close()
    path.write_text(text.replace("a\\S1","S1"))
    for load in (lambda:read_statistic(path,"Count",names),lambda:read_labels(path,names)):
        with pytest.raises(ValueError,match="ambiguous"):
            load()
    path.write_text(text.replace("19\n","bad\n"))
    assert read_statistic(path,"Count",names[:2],sources=names)==dict(zip(names[:2],[1,18]))


def test_grouped_metadata_and_channels(app,tmp_path):
    for i, group in enumerate(["left","right"]):
        folder = tmp_path/group
        folder.mkdir()
        a = np.arange(2*80*100,dtype=np.uint16).reshape(2,80,100)+i
        tifffile.imwrite(folder/"Group_01_A.tif",a,metadata={"axes":"CYX"})
    w = fpb.launch()
    ready(w)
    w.recursive.setChecked(True)
    w.load(tmp_path)
    ready(w)
    assert w.meta.rowCount()==2
    assert w.meta.item(0,3).text()=="A"
    w.from_parent()
    ready(w)
    assert list(w.result.measurements.group.unique())==["left","right"]
    w.meta.selectRow(0)
    w.bulk_field.setCurrentIndex(2)
    w.bulk_value.setText("B")
    w.apply_bulk()
    w.use_selected(False)
    ready(w)
    assert w.result.selected==["right/Group_01_A.tif"]
    assert set(w.result.measurements.section)=={""}
    w.use_selected(True)
    w.move_channel(1,-1)
    ready(w)
    key="left/Group_01_A.tif"
    assert list(w.result.ranges)==["C2","C1"]
    assert np.array_equal(w.result.images[key][0],w.base.images[key][1])
    w.channels.item(0,4).setCheckState(Qt.Unchecked)
    w.orient(key,"rotate-right")
    ready(w)
    assert w.result.images[key].shape==(1,100,80)
    assert list(w.result.measurements.section)==["B",""]
    assert np.array_equal(w.result.images[key][0], np.rot90(w.base.images[key][1],-1))
    w.quick_grid()
    ready(w)
    assert len(w.result.selected)==2
    w.close()


def test_automatic_depth_change(app,tmp_path,monkeypatch):
    from PySide6.QtTest import QTest
    from FigurePanelBuilder import desktop
    path=tmp_path/"planes.tif"
    stack=np.arange(3*2*20*30,dtype=np.uint16).reshape(3,2,20,30)
    tifffile.imwrite(path,stack,metadata={"axes":"ZCYX"},photometric="minisblack")
    w=fpb.launch(path)
    try:
        ready(w)
        w.steps[1].click()
        ready(w)
        w.channels.item(0,0).setText("DNA")
        w.channels.cellWidget(0,5).setCurrentText("Red")
        w.move_channel(0,1)
        w.merge.setChecked(False)
        QTest.keyClick(w.projection,Qt.Key_End)
        ready(w)
        assert w.projection.currentText()=="First slice"
        assert w.pages.currentIndex()==1
        assert w.result.settings["projection"]=="first",w.status.text()
        assert list(w.result.ranges)==["C2","DNA"]
        assert not w.merge.isChecked()
        assert w.channels.cellWidget(0,5).currentText()=="Red"
        np.testing.assert_array_equal(next(iter(w.result.images.values())),stack[0,::-1])
        capture(w,1)
        from PySide6.QtWidgets import QPushButton
        app.processEvents()
        visible=[b for b in w.channels.findChildren(QPushButton) if b.property("rgb") and b.isVisible()]
        assert len(visible)==2
        for row in range(2):
            swatch=w.channels.cellWidget(row,3)
            assert swatch in visible
            assert swatch.geometry().left()==w.channels.columnViewportPosition(3)
            assert swatch.geometry().top()==w.channels.rowViewportPosition(row)
        old=w.base
        def fail(*args,**kwargs):
            raise OSError("Source unavailable")
        monkeypatch.setattr(desktop,"_analyze",fail)
        QTest.keyClick(w.projection,Qt.Key_Home)
        ready(w)
        assert w.base is old
        assert w.projection.currentText()=="First slice"
        assert w.result.settings["projection"]=="first"
        assert "Source unavailable" in w.status.text()
    finally:
        w.close()


def test_group_summary_after_batched_labels(app):
    w=fpb.launch()
    try:
        ready(w)
        w.updating=True
        for i in range(w.meta.rowCount()):
            w.meta.item(i,1).setText("A" if i<4 else "B")
            w.meta.item(i,2).setText(str(i))
        w.meta.item(0,1).setText("")
        w.meta.item(1,2).setText("  ")
        w.meta.item(2,4).setCheckState(Qt.Unchecked)
        w.updating=False
        w.refresh()
        ready(w)
        text=w.image_count.text()
        assert all(t in text for t in ("5 of 6 images","2 groups","4 subjects","2 unassigned")),text
        w.meta.item(0,1).setText("A")
        w.meta.item(1,2).setText("1")
        ready(w)
        assert "0 unassigned" in w.image_count.text()
        w.load(None)
        ready(w)
        capture(w,0)
        capture(w,1)
        if os.environ.get("FPB_CAPTURE"):
            folder=Path(os.environ["FPB_CAPTURE"])
            for step in (1,2):
                (folder/f"demo-{step}.png").write_bytes((folder/f"step{step}-1240.png").read_bytes())
    finally:
        w.close()


def test_real_stack(app,tmp_path):
    path=tmp_path/"sample.tif"
    tifffile.imwrite(path,np.arange(200,dtype=np.uint16).reshape(2,10,10),metadata={"axes":"ZYX"})
    w=fpb.launch(path)
    ready(w)
    assert w.result.measurements["mean"].iloc[0]==149.5
    w.projection.setCurrentIndex(1)
    assert w.result is None
    w.reload()
    ready(w)
    assert w.result.measurements["mean"].iloc[0]==99.5
    w.channels.item(0,1).setText("900")
    ready(w)
    assert w.result is None and "limits" in w.status.text()
    w.reset_limits()
    ready(w)
    assert w.result is not None
    w.close()


def test_module_entry(app):
    runpy.run_module("FigurePanelBuilder",run_name="__main__")
    w = next(x for x in app.topLevelWidgets() if x.isVisible() and x.windowTitle()=="FigurePanelBuilder")
    ready(w)
    assert w.result is not None
    w.close()


def test_failed_open_disables_export(app,tmp_path):
    w=fpb.launch()
    ready(w)
    w.load(tmp_path)
    ready(w)
    assert w.result is None
    assert "Could not open" in w.status.text()
    w.destination.setText(str(tmp_path/"bad"))
    w.export()
    ready(w)
    assert not (tmp_path/"bad").exists()
    assert w.reload_button.text()=="Retry" and w.folder.text()==str(tmp_path)
    tifffile.imwrite(tmp_path/"Repaired_S1.tif",np.arange(256,dtype=np.uint16).reshape(16,16))
    w.reload_button.click()
    ready(w)
    assert w.reload_button.text()=="Reload" and w.meta.rowCount()==1
    assert w.result is not None and w.next.isEnabled()
    w.load(None)
    ready(w)
    assert w.result.selected==["Control_S1","Treated_S2"]
    w.close()


def test_long_external_labels_keep_editable_names(app,tmp_path):
    from xml.etree import ElementTree
    from PySide6.QtTest import QTest
    w=fpb.launch()
    try:
        ready(w)
        w.resize(1200,800)
        w.steps[3].click()
        ready(w)
        name=w.result.selected[0]
        channel=next(iter(w.result.ranges))
        group=w.group_name.currentText()
        long="Long sample identifier " * 5 + "A"
        w.rows.item(0,1).setText(long)
        w.heading_text.selectAll()
        QTest.keyClicks(w.heading_text,long)
        w.label_text[channel]=long
        w.fields["subject_rotation"].setCurrentText("Rotate left")
        w.changed()
        ready(w)
        expected={("subject",name),("heading",group),("channel",channel)}
        assert set(w.layout_image.info["shortened_labels"])==expected
        assert "shortened" in w.summary.text()
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"fit-labels.png"))
        editor=w.dialogs["External labels"]
        for key in expected:
            editor.select_text(key)
            assert editor.text.text()==long
        w.steps[4].click()
        ready(w)
        w.resize(895,615)
        QApplication.processEvents()
        assert w.label_warning.isVisible() and "shortened" in w.label_warning.text()
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"fit-export.png"))
        folder=w.result.export(tmp_path/"fitted",**w.options)
        svg=ElementTree.parse(folder/"figure.svg")
        labels=[node.text for node in svg.iter() if node.tag.endswith("}text") and node.text]
        assert sum(label.endswith("...") for label in labels)>=3
        assert w.options["design"]["label_text"][channel]==long
        assert w.options["row_labels"][name]==long
        w.steps[3].click()
        ready(w)
        w.width_px.setValue(1100)
        ready(w)
        assert w.layout_image.info["shortened_labels"]==[]
        assert "shortened" not in w.summary.text()
        w.steps[4].click()
        ready(w)
        assert not w.label_warning.isVisible()
        w.steps[3].click()
        ready(w)
        assert w.options["row_labels"][name]==long
        w.width_px.setValue(220)
        ready(w)
        assert "shortened" in w.summary.text()
        for key in ("groups","channels","subjects"):
            w.fields[key].setChecked(False)
        ready(w)
        assert "shortened" not in w.summary.text()
    finally:
        w.close()


def test_wrapped_labels_keep_single_edit_target(app,tmp_path):
    from xml.etree import ElementTree
    w=fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        label="Sample one upper section left hemisphere"
        w.rows.item(0,1).setText(label)
        ready(w)
        name=w.result.selected[0]
        controls=w.layout_image.info["controls"]["labels"]
        targets=[area for key,area in controls if key==("subject",name)]
        assert len(targets)==1
        assert targets[0][3]>w.fields["subject"].value()
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"java-wrap.png"))
        folder=w.result.export(tmp_path/"wrapped",**w.options)
        svg=ElementTree.parse(folder/"figure.svg")
        lines=[node.text for node in svg.iter() if node.tag.endswith("}text") and
               node.text and node.text.split()[0] in label.split()]
        assert len(lines)>1 and " ".join(lines)==label
        assert Image.open(folder/"figure.png").size==w.layout_image.size
        w.fields["subject_rotation"].setCurrentText("Rotate left")
        w.rows.item(0,1).setText("Sample one")
        ready(w)
        targets=[area for key,area in w.layout_image.info["controls"]["labels"] if key==("subject",name)]
        assert len(targets)==1 and targets[0][2]==w.fields["subject"].value()
    finally:
        w.close()


def test_move_complete_groups(app,tmp_path):
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtTest import QTest
    w=fpb.launch()
    def click(text):
        b=next(b for b in w.pages.currentWidget().findChildren(QPushButton) if b.text()==text)
        assert b.visibleRegion().contains(b.rect().center())
        QTest.mouseClick(b,Qt.LeftButton)
        ready(w)
    try:
        ready(w)
        w.resize(895,615)
        w.steps[2].click()
        ready(w)
        w.steps[3].click()
        ready(w)
        click("All in one row")
        click("Move down")
        assert w.result.selected==["Treated_S2","Control_S1"]
        w.steps[2].click()
        ready(w)
        w.select_field("Control_S3")
        ready(w)
        w.steps[3].click()
        ready(w)
        assert w.result.selected==["Treated_S2","Control_S3"]
        QTest.mouseClick(w.group_list.viewport(),Qt.LeftButton,
                         pos=w.group_list.visualItemRect(w.group_list.item(0)).center())
        click("Move down")
        w.steps[2].click()
        ready(w)
        w.mode.setCurrentText("All images")
        ready(w)
        w.steps[3].click()
        ready(w)
        groups=w.group_list
        QTest.mouseClick(groups.viewport(),Qt.LeftButton,pos=groups.visualItemRect(groups.item(0)).center())
        assert groups.isVisible() and groups.count()==2 and w.rows.rowCount()==6
        original=w.result.selected.copy()
        click("All in one row")
        click("Move down")
        assert w.result.selected==original[3:]+original[:3]
        assert groups.currentRow()==1 and w.group_name.currentText()=="Control"
        assert w.preview.areas[0][0]=="Treated_S1"
        assert [x.text() for x in groups.selectedItems()]==["Row 1    Control"]
        first=groups.visualItemRect(groups.item(0)).center()
        QTest.mouseClick(groups.viewport(),Qt.LeftButton,Qt.ControlModifier,first)
        assert len(groups.selectedItems())==2,[item.text() for item in groups.selectedItems()]
        click("Row +")
        assert w.assignments=={"Control":2,"Treated":2}
        click("Row −")
        assert w.assignments=={"Control":1,"Treated":1}
        click("One group per row")
        assert w.assignments=={"Treated":1,"Control":2}
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"group-order.png"))
        tabs=w.row_tabs.tabBar()
        QTest.mouseClick(tabs,Qt.LeftButton,pos=tabs.tabRect(1).center())
        assert w.rows.isVisible()
        w.rows.setCurrentCell(1,0)
        click("Move up")
        assert w.result.selected[:2]==["Treated_S2","Treated_S1"]
        w.rows.item(0,1).setText("Custom section")
        ready(w)
        assert w.row_label("Treated_S2")=="Custom section"
    finally:
        w.close()


def test_layout_controls_change_figure(app, tmp_path):
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtTest import QTest

    w = fpb.launch()

    def click(text):
        button = next(b for b in w.pages.currentWidget().findChildren(QPushButton)
                      if b.text() == text)
        assert button.visibleRegion().contains(button.rect().center()), text
        QTest.mouseClick(button, Qt.LeftButton)
        ready(w)

    try:
        ready(w)
        w.resize(895,615)
        QTest.mouseClick(w.steps[3], Qt.LeftButton)
        ready(w)
        initial = w.preview.sceneRect()
        click("All in one row")
        assert w.preview.sceneRect().width() > initial.width()
        assert w.preview.sceneRect().height() < initial.height()
        first, second = [box for _,box in w.preview.areas]
        assert first[1] == second[1] and first[2] < second[0]
        click("One group per row")
        assert w.preview.sceneRect() == initial
        w.heading_text.selectAll()
        QTest.keyClicks(w.heading_text, "Test group")
        w.align.setCurrentText("Right")
        ready(w)
        for name in ("Spacing","External labels","Annotations"):
            click(name + "…")
            assert w.dialogs[name].isVisible()
            w.dialogs[name].close()
        before = w.preview.scene().items()[0].pixmap().toImage()
        w.fields["mode"].setCurrentText("Channel name")
        w.bar_corner.setCurrentText("Bottom left")
        ready(w)
        assert w.preview.scene().items()[0].pixmap().toImage() != before
        output = w.result.export(tmp_path/"grouped", **w.options)
        svg = (output/"figure.svg").read_text(encoding="utf8")
        assert "Test group" in svg and svg.count(">Nuclei</text>") == 4
        assert Image.open(output/"figure.png").size == (initial.width(), initial.height())
        name = w.result.selected[0]
        w.calibration[name] = (.25,.75)
        w.orientations[name] = "rotate-right"
        assert w.pixel_sizes([name])[name] == .75
    finally:
        w.close()


def test_individual_panel_formats(app,tmp_path):
    import pandas as pd
    w = fpb.launch()
    try:
        ready(w)
        w.steps[4].click()
        ready(w)
        w.resize(895,615)
        assert w.dpi.minimum()==72
        for fmt in ("tiff","png","svg"):
            for key in ("tiff","png","svg"):
                w.formats[key].setChecked(fmt==key)
            folder = tmp_path/fmt
            w.destination.setText(str(folder))
            assert w.formats["panels"].isEnabled()==(fmt!="svg")
            if fmt=="tiff":
                assert "PNG" not in w.files.text()
                w.steps[3].click()
                ready(w)
                w.steps[4].click()
                ready(w)
                assert "TIFF stack" in w.files.text()
            w.inline_build.click()
            ready(w)
            assert w.output_path==folder, w.status.text()
            paths = pd.read_csv(folder/"manifest.csv",keep_default_na=False)
            assert all((folder/name).is_file() for name in paths.file if name)
            assert len(list((folder/"Supporting files"/"panels").glob("*.tif")))==(2 if fmt=="tiff" else 0)
            assert len(list((folder/"Supporting files"/"panels").glob("*.png")))==(6 if fmt=="png" else 0)
            if fmt=="tiff":
                assert (paths.file!="").sum()==4
                assert (paths.loc[paths.column==3,"file"]=="").all()
            elif fmt=="svg":
                assert not paths.file.any()
    finally:
        w.close()



def test_subject_export_with_repeated_sections(app,tmp_path):
    import pandas as pd
    import re
    source=tmp_path/"sections"
    source.mkdir()
    for subject,section,value in [("One",1,10),("One",2,30),("Two",1,80),("Three",1,50)]:
        plane=np.full((100,160),value,dtype=np.uint8)
        plane[0,:]=0
        tifffile.imwrite(source/f"Test_{subject}_{section}.tif",plane)
    w=fpb.launch(source)
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        w.pixel.setText("0.5")
        w.orient("Test_Three_1.tif","rotate-right")
        ready(w)
        w.steps[4].click()
        ready(w)
        output=tmp_path/"results"
        w.destination.setText(str(output))
        w.next.click()
        ready(w)
        support=output/"Supporting files"
        assert (support/"manifest.csv").exists(),w.status.text()
        manifest=pd.read_csv(support/"manifest.csv")
        selection=pd.read_csv(support/"selection.csv").set_index("Subject",drop=False)
        java=Path(__file__).resolve().parents[2]/"src/main/java/fpb/record"
        for table,writer in ((manifest,"ManifestWriter"),(selection,"SelectionWriter")):
            text=(java/(writer+".java")).read_text("utf8").split("COLUMNS =",1)[1].split(";",1)[0]
            assert list(table.columns)==re.findall(r'"(\w+)"',text)
        assert len(selection)==3 and selection.loc["One","SectionCount"]==2
        assert selection.loc["One","Value"]==20
        assert selection.loc["One","Deviation"]==pytest.approx(-.5)
        assert set(selection.GroupMean)=={50}
        assert selection.loc["Three","Chosen"]==selection.loc["Three","Suggested"]=="yes"
        assert len(pd.read_csv(support/"section_selection.csv"))==4
        panel=manifest.iloc[0]
        assert panel.ChannelIndex==0 and panel.Subject=="Three"
        assert panel.WidthPx==100 and panel.HeightPx==160
        assert panel.PixelWidthUm==panel.PixelHeightUm==.5
        assert panel.CalibrationSource=="user-entered"
        methods=(support/"methods.txt").read_text("utf8")
        assert "Test_Three_1.tif" in methods and "0.5 x 0.5 micrometres per pixel" in methods
        assert "SHARED DISPLAY RANGES" in methods and "SUGGESTED METHODS TEXT" in methods
        assert panel.GroupRank==1 and panel.StatisticValue==panel.GroupMean==50
        assert Path(panel.SourceFile)==source/"Test_Three_1.tif"
        assert Path(panel.PanelFile).is_file() and output in Path(panel.PanelFile).parents
    finally:
        w.close()


@pytest.mark.skipif(not (os.getenv("FPB_PLUGIN") and os.getenv("FPB_IMAGEJ_JAR")),
                    reason="Needs the Fiji plugin and ImageJ")
def test_panel_names_match_fiji_writer(tmp_path):
    import subprocess
    from types import SimpleNamespace
    import pandas as pd
    from FigurePanelBuilder.wizard_export import panel_names

    Image.new("RGB", (100,100), "blue").save(tmp_path/"source.png")
    source = tmp_path/"Write.java"
    source.write_text("""
import fpb.figure.*;
import java.io.File;
import java.util.ArrayList;
class Write {
    public static void main(String[] args) throws Exception {
        var records = new ArrayList<PanelRecord>();
        for (String key: new String[]{"first","second"}) {
            int c = 0;
            for (String label: new String[]{"A/B","A B","channels","Merge"}) {
                records.add(new PanelRecord(new File("source.png"),".WT","M  01","S1",
                    key,label,label,c == 3 ? -1 : c,100,100,0.5,0.5,null));
                c++;
            }
        }
        var out = new FigureWriter().writeFigure(new File("fixture"),"Test",records,
                                                 PanelConfig.builder().build());
        System.out.println(out.figureDirectory().getAbsolutePath());
    }
}
""","utf8")
    cp = os.pathsep.join([os.environ["FPB_PLUGIN"],os.environ["FPB_IMAGEJ_JAR"]])
    out = subprocess.check_output(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2",
        "-Xmx256m","-cp",cp,str(source)],cwd=tmp_path,text=True,timeout=30,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    root = Path(out.strip().splitlines()[-1])
    keys = ["first","second"]
    data = pd.DataFrame(dict(image=keys,group=".WT",subject="M  01",section="S1"))
    result = SimpleNamespace(measurements=data,selected=keys,ranges=["A/B","A B","channels"])
    files = panel_names(result,True,True,True)
    actual = {p.relative_to(root) for p in (root/"Supporting files"/"panels").iterdir()}
    assert len(actual)==10 and actual==set(files.values())


def test_project_names_preserve_fiji_labels_and_protect_collisions():
    from FigurePanelBuilder.wizard_export import project_names
    rows = [("WT","M01","S1"), ("wt","M01","S1"), ("KO/1","M02","")]
    names = list(project_names(rows, [("Merge",3), ("A B",4), ("A/B",6)]))
    assert names[0] == ("WT_M01_S1", ["WT_M01_S1_Merge_C3","WT_M01_S1_A_B",
                                      "WT_M01_S1_A_B_C6","WT_M01_S1_Merge"])
    assert names[1][0] == "wt_M01_S1_2"
    assert names[2][0] == "KO_1_M02"
    assert len({p.casefold() for _, channels in names for p in channels}) == 12


def test_export_report_tracks_figure_edits(app,tmp_path,monkeypatch):
    from FigurePanelBuilder import desktop
    from PySide6.QtTest import QTest
    opened=[]
    class Folder:
        @staticmethod
        def openUrl(url):
            opened.append(Path(url.toLocalFile()))
            return len(opened)==1
    monkeypatch.setattr(desktop,"QDesktopServices",Folder)
    w=fpb.launch()
    try:
        def click(button):
            QTest.mouseClick(button,Qt.LeftButton)
            ready(w)
        ready(w)
        click(w.steps[4])
        path=tmp_path/"Before edits"
        w.destination.setText(str(path))
        click(w.inline_build)
        assert w.open_output.isEnabled(),w.status.text()
        original=(path/"figure.png").read_bytes()
        click(w.open_output)
        assert opened==[path]
        click(w.steps[3])
        click(w.steps[4])
        assert w.export_log.isVisible() and w.open_output.isEnabled()
        click(w.steps[3])
        w.width_px.setValue(w.width_px.value()+40)
        ready(w)
        click(w.steps[4])
        if os.environ.get("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"export-edited.png"))
        assert not w.open_output.isEnabled() and not w.export_log.isVisible()
        assert w.files.isVisible() and w.progress_bar.value()==0
        assert "complete" not in w.status.text().lower()
        assert (path/"figure.png").read_bytes()==original
        new_path=tmp_path/"After edits"
        w.destination.setText(str(new_path))
        click(w.build_button)
        assert (new_path/"figure.png").read_bytes()!=original
        click(w.open_output)
        assert opened==[path,new_path]
        assert "could not open" in w.status.text().lower()
        new_path.rename(tmp_path/"Moved")
        click(w.open_output)
        assert opened==[path,new_path]
        assert "moved" in w.status.text().lower()
        assert not w.open_output.isEnabled()
    finally:
        w.close()


def check_imagej_stacks(tmp_path,stacks,pixel_um):
    if os.environ.get("FPB_IMAGEJ_JAR"):
        # Keep JVM startup and its Windows exception handlers outside the Qt process.
        import subprocess
        source=tmp_path/"CheckStacks.java"
        source.write_text("""
class CheckStacks {
    public static void main(String[] paths) {
        if (paths.length<2) throw new AssertionError("No stacks supplied");
        double expected=Double.parseDouble(paths[0]);
        for (int i=1;i<paths.length;i++) {
            String path=paths[i];
            ij.ImagePlus image=ij.IJ.openImage(path);
            if (image==null) throw new AssertionError(path);
            try {
                ij.measure.Calibration cal=image.getCalibration();
                double factor="nm".equals(cal.getUnit()) ? .001 : 1.;
                if (image.getNChannels()!=2 || image.getNSlices()!=1 || image.getNFrames()!=1 ||
                    !"Nuclei".equals(image.getStack().getSliceLabel(1)) ||
                    !"Signal".equals(image.getStack().getSliceLabel(2)) ||
                    !("um".equals(cal.getUnit()) || "µm".equals(cal.getUnit()) || "nm".equals(cal.getUnit())) ||
                    !(Math.abs(cal.pixelWidth*factor/expected-1)<1e-6 && Math.abs(cal.pixelHeight*factor/expected-1)<1e-6))
                    throw new AssertionError("Incorrect stack dimensions, labels or calibration for "+path);
            } finally {
                image.close();
            }
        }
    }
}
""","utf8")
        subprocess.run(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2",
            "-Xmx256m","-Dfile.encoding=UTF-8","-cp",os.environ["FPB_IMAGEJ_JAR"],str(source),str(pixel_um),*stacks],
            cwd=tmp_path,timeout=30,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def test_export_formats_scaling_stacks_and_cancel(app,tmp_path):
    from PySide6.QtTest import QTest
    import pandas as pd

    w = fpb.launch()
    try:
        ready(w)
        QTest.mouseClick(w.steps[4],Qt.LeftButton)
        ready(w)
        assert w.proof.isVisible() and not w.proof.pixmap().isNull()
        w.scale_box.setCurrentIndex(1)
        w.dpi.setValue(600)
        for k in ("all_png","all_tiff"):
            QTest.mouseClick(w.formats[k],Qt.LeftButton)
        ready(w)
        folder = tmp_path/"bundle"
        w.destination.setText(str(folder))
        assert w.inline_build.isVisible()
        QTest.mouseClick(w.inline_build,Qt.LeftButton)
        assert w.export_log.isVisible() and not w.inline_build.isEnabled()
        assert w.cancel_export.isEnabled() and not w.cancel_button.isEnabled()
        QTest.mouseClick(w.cancel_export,Qt.LeftButton)
        ready(w)
        assert w.cancel_button.isEnabled()
        assert not folder.exists() and not list(tmp_path.iterdir())
        assert "cancelled" in w.status.text()
        assert "cancelled" in w.export_log.toPlainText()
        assert w.inline_build.isEnabled()
        QTest.mouseClick(w.next,Qt.LeftButton)
        ready(w)
        assert w.output_path==folder, w.status.text()
        assert w.progress_bar.value()==w.progress_bar.maximum()
        assert w.open_output.isEnabled() and not w.cancel_export.isEnabled()
        log = w.export_log.toPlainText()
        assert w.export_log.isVisible() and "figure.svg" in log and "cancelled" not in log
        assert log.startswith(f"Wrote {sum(p.is_file() for p in folder.rglob('*'))} files")
        assert "25 files in Supporting files/All project images" in log
        assert w.export_log.isVisible()
        if os.environ.get("FPB_CAPTURE"):
            w.resize(895,615)
            QApplication.processEvents()
            assert not w.pages.widget(4).verticalScrollBar().maximum()
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"saved.png"))
        w.destination.setText(str(tmp_path/"other"))
        assert w.files.isVisible() and not w.export_log.isVisible()
        for key in ("png","svg","tiff"):
            w.formats[key].setChecked(False)
        assert not w.next.isEnabled() and not w.inline_build.isEnabled()
        png = Image.open(folder/"figure.png")
        assert png.size==tuple(2*n for n in w.result.render(**w.options).size)
        assert png.info["dpi"][0]==pytest.approx(600,abs=.1)
        assert np.array_equal(png,Image.open(folder/"figure.tif"))
        assert (folder/"figure.svg").is_file()
        project = folder/"Supporting files"/"All project images"
        assert len(list(project.glob("*.tif")))==6
        assert len(list(project.glob("*.png")))==18
        _, group, subject, section, _ = next(iter(w.metadata_rows()))
        stem = "_".join(filter(None, (group, subject, section)))
        assert pd.read_csv(project/"images.csv").prefix.iloc[0] == stem
        assert (project/(stem+"_Merge.png")).is_file()
        with tifffile.TiffFile(project/(stem+"_channels.tif")) as stack:
            assert stack.imagej_metadata["Labels"]==["Nuclei","Signal"]
            assert stack.imagej_metadata["channels"]==2
            assert stack.pages[0].tags["XResolution"].value==(20000,1)
            assert np.array_equal(stack.asarray()[0],Image.open(project/(stem+"_Nuclei.png")))
        support = folder/"Supporting files"
        chart = support/"group_quantification.png"
        with Image.open(chart) as plot:
            assert np.allclose(plot.info["dpi"],(600,600),atol=.02)
        if os.environ.get("FPB_CAPTURE"):
            from shutil import copyfile
            copyfile(chart,Path(os.environ["FPB_CAPTURE"])/chart.name)
        panels = pd.read_csv(support/"manifest.csv")
        assert len(panels)==6 and panels.ChannelIndex.tolist()==[0,1,-1]*2
        assert set(panels[panels.ChannelIndex==-1].DisplayMin)=={"not available"}
        for panel in panels[panels.ChannelIndex!=-1].itertuples():
            values=w.result.images[panel.SourceImageId][panel.ChannelIndex]
            assert float(panel.ClippedLowPct)==pytest.approx(100*np.mean(values<float(panel.DisplayMin)))
            assert float(panel.ClippedHighPct)==pytest.approx(100*np.mean(values>float(panel.DisplayMax)))
        table = pd.read_csv(support/"group_quantification.csv")
        assert len(table)==12 and table.Chosen.sum()==4
        assert np.allclose(table.groupby("ChannelIndex").ZScore.std(),1)
        assert len(list((support/"panels").glob("*.png")))==6
        assert len(list((folder/"Supporting files"/"panels").glob("*.tif")))==len(w.result.selected)
        assert not (folder/"panels").exists()
        stacks=[]
        for _, row in panels[panels.ChannelIndex==0].iterrows():
            stem = "_".join(str(v) for v in (row.Group,row.Subject,row.Section) if pd.notna(v))
            stack_path = support/"panels"/(stem+"_channels.tif")
            assert Path(row.PanelFile)==support/"panels"/(stem+"_Nuclei.png")
            with tifffile.TiffFile(stack_path) as stack:
                assert stack.imagej_metadata["channels"]==2
                assert stack.imagej_metadata["hyperstack"]
                assert stack.imagej_metadata["Labels"]==["Nuclei","Signal"]
                assert stack.pages[0].tags["XResolution"].value==(20000,1)
                for label, plane in zip(("Nuclei","Signal"), stack.asarray(), strict=True):
                    with Image.open(support/"panels"/(stem+"_"+label+".png")) as rendered:
                        assert np.array_equal(plane,np.asarray(rendered))
            stacks.append(str(stack_path))
        check_imagej_stacks(tmp_path,stacks,.5)
        assert (support/"methods.txt").is_file()
        for box in w.formats.values():
            if box.isChecked():
                box.click()
        assert not w.next.isEnabled()
        w.formats["svg"].click()
        only = tmp_path/"vector"
        w.destination.setText(str(only))
        QTest.mouseClick(w.next,Qt.LeftButton)
        ready(w)
        assert (only/"figure.svg").exists(), w.status.text()
        assert not (only/"figure.png").exists()
        assert not (only/"figure.tif").exists()
        assert not (only/"panels").exists()
        assert not (only/"measurements.csv").exists()
        assert not (only/"Supporting files"/"All project images").exists()
    finally:
        w.close()


@pytest.mark.parametrize("extension",["json","xml"])
def test_relink_existing_folder_and_statistic(app,tmp_path,monkeypatch,extension):
    from PySide6.QtWidgets import QFileDialog
    from PySide6.QtTest import QTest
    import shutil
    folder=tmp_path/"images"
    folder.mkdir()
    for i in range(3):
        tifffile.imwrite(folder/f"G_S{i}.tif",np.arange(10000,dtype=np.uint16).reshape(100,100)+i)
    saved=tmp_path/"originals"
    shutil.copytree(folder,saved)
    csv=tmp_path/"counts.csv"
    csv.write_text("File,Count\nG_S0.tif,1\nG_S1.tif,20\nG_S2.tif,90\n",encoding="utf8")
    backup=tmp_path/"original-counts.csv"
    shutil.copyfile(csv,backup)
    project=tmp_path/("selection.fpb."+extension)
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(project),""))
    w=fpb.launch(folder)
    try:
        ready(w)
        w.stat_source.setCurrentIndex(1)
        w.stat_file.setText(str(csv))
        w.stat_column.setCurrentText("Count")
        w.steps[2].click()
        ready(w)
        assert w.result.selected==["G_S1.tif"],w.status.text()
        w.calibration["G_S1.tif"]=(.5,.75)
        w.length.setText("10")
        w.show_bar.setChecked(True)
        w.scale_box.setCurrentIndex(2)
        w.formats["all_tiff"].setChecked(True)
        w.destination.setText(str(tmp_path/"results"))
        w.steps[3].click()
        ready(w)
        before=np.asarray(w.result.render(**w.options))
        w.save_project_button.click()
        ready(w)
        assert project.exists(),w.status.text()
    finally:
        w.close()
    if extension=="xml" and os.getenv("FPB_PLUGIN"):
        project=java_resave(project)
    original=project.read_bytes()
    tifffile.imwrite(folder/"G_S0.tif",np.zeros((100,100),dtype=np.uint16))
    w=fpb.launch()
    try:
        ready(w)
        current=w.base
        monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
        w.open_project_button.click()
        ready(w)
        assert w.base is current and w.relink_button.isVisible(),w.status.text()
        assert "images" in w.relink_button.text()
        monkeypatch.setattr(QFileDialog,"getExistingDirectory",lambda *a:"")
        QTest.mouseClick(w.relink_button,Qt.LeftButton)
        assert w.base is current and w.relink_button.isVisible()
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/f"locate-images-{extension}.png"))
        csv.write_text("File,Count\nG_S0.tif,500\n",encoding="utf8")
        monkeypatch.setattr(QFileDialog,"getExistingDirectory",lambda *a:str(saved))
        w.relink_button.click()
        ready(w)
        assert w.base is current and "CSV" in w.relink_button.text(),w.status.text()
        monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(csv),""))
        w.relink_button.click()
        ready(w)
        assert w.base is current and w.relink_button.isVisible()
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/f"locate-table-{extension}.png"))
        monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(backup),""))
        w=open_another(w,w.relink_button)
        assert not w.relink_button.isVisible() and w.base is not current,w.status.text()
        assert w.source==saved and Path(w.stat_file.text())==backup
        assert w.result.selected==["G_S1.tif"]
        assert w.show_bar.isChecked() and w.length.text()=="10"
        assert w.scale_box.currentIndex()==2 and w.formats["all_tiff"].isChecked()
        assert Path(w.destination.text()).resolve()==tmp_path/"results"
        w.steps[3].click()
        ready(w)
        assert np.array_equal(before,w.result.render(**w.options))
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/f"restored-{extension}.png"))
        assert project.read_bytes()==original
    finally:
        w.close()


def test_reopen_project_and_refuse_changed_source(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from PySide6.QtTest import QTest

    root = tmp_path/"images"
    root.mkdir()
    for name,planes in list(fpb.demo().items())[:3]:
        tifffile.imwrite(root/f"{name}.tif",np.stack((planes,planes//2)),
                         metadata={"axes":"ZCYX"},photometric="minisblack")
    project = tmp_path/"test.fpb.json"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(project),""))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
    w = fpb.launch(root)
    try:
        ready(w)
        w.meta.item(0,4).setCheckState(Qt.Unchecked)
        w.channels.item(0,0).setText("Blue nuclei")
        w.move_channel(0,1)
        w.mode.setCurrentIndex(0)
        w.orient("Control_S2.tif","rotate-right")
        w.fields["mode"].setCurrentIndex(1)
        w.steps[3].click()
        ready(w)
        w.rows.item(0,1).setText("Label")
        ready(w)
        w.projection.setCurrentIndex(1)
        w.reload()
        ready(w)
        assert w.result.settings["projection"]=="mean", w.status.text()
        assert w.result.selected==["Control_S2.tif","Control_S3.tif"]
        assert list(w.result.ranges)==["C2","Blue nuclei"]
        assert w.rows.item(0,1).text()=="Label"
        w.channels.item(0,1).setText("5")
        w.scale_box.setCurrentIndex(2)
        w.formats["all_png"].click()
        ready(w)
        before = np.asarray(w.result.render(**w.options))
        QTest.mouseClick(w.save_project_button,Qt.LeftButton)
        ready(w)
        original = project.read_bytes()
        QTest.mouseClick(w.save_project_button,Qt.LeftButton)
        ready(w)
        assert "protected" in w.status.text()
        assert project.read_bytes()==original
    finally:
        w.close()

    w = fpb.launch()
    try:
        ready(w)
        root.rename(tmp_path/"moved")
        monkeypatch.setattr(QFileDialog,"getExistingDirectory",lambda *a:str(tmp_path/"moved"))
        w=open_another(w)
        assert w.pages.currentIndex()==3,w.status.text()
        assert w.result.ranges["Blue nuclei"][0]==5
        assert w.formats["all_png"].isChecked()
        assert w.scale_box.currentIndex()==2
        assert w.orientations["Control_S2.tif"]=="rotate-right"
        assert np.array_equal(before,w.result.render(**w.options))
        current = w.base
        changed = tmp_path/"moved"/"Control_S2.tif"
        planes = tifffile.imread(changed)
        planes.flat[0] += 1
        tifffile.imwrite(changed,planes,metadata={"axes":"ZCYX"},photometric="minisblack")
        QTest.mouseClick(w.open_project_button,Qt.LeftButton)
        ready(w)
        assert "Source images changed" in w.status.text()
        assert w.base is current
    finally:
        w.close()


def test_calibrated_series_and_rotated_scale_bars(app,tmp_path):
    file = tmp_path/"Mouse.ome.tif"
    with tifffile.TiffWriter(file,ome=True) as writer:
        for i in range(2):
            writer.write(np.arange(120*160,dtype=np.uint16).reshape(120,160)+i,
                         metadata={"axes":"YX","PhysicalSizeX":500,"PhysicalSizeXUnit":"nm",
                                   "PhysicalSizeY":1.0,"PhysicalSizeYUnit":"µm"})
    w = fpb.launch(file)
    try:
        ready(w)
        names = ["Mouse.ome.tif#series=1","Mouse.ome.tif#series=2"]
        assert list(w.base.images)==names
        assert w.show_bar.isChecked()
        assert w.calibration_pair(names[0])==[.5,1.]
        w.mode.setCurrentIndex(0)
        w.steps[3].click()
        w.orient(names[0],"rotate-right")
        ready(w)
        assert w.options["pixel_size_um"]=={names[0]:1.,names[1]:.5}
        from FigurePanelBuilder.layout import compose
        import xml.etree.ElementTree as ET
        args=dict(w.options)
        args["width"]=args.pop("panel_width")
        args["scale_bar_um"]=20
        canvas,svg,_,_=compose(w.result,**args)
        root=ET.fromstring(svg)
        bars=[node for node in root if node.tag.endswith("}rect") and node.get("fill")=="white"
              and node.get("width")!="100%"]
        # The turned image occupies 165 of the 220 cell pixels. Only those
        # 165 pixels carry the horizontal calibration after rotating.
        assert [int(bar.get("width")) for bar in bars]==[28,55]
        for bar in bars:
            x,y,length=[int(bar.get(key)) for key in ("x","y","width")]
            assert np.all(np.array(canvas)[y,x:x+length]==255)
        w.calibration[names[1]]=(2.,3.)
        assert w.calibration_pair(names[1])==(2.,3.)
    finally:
        w.close()
    path = tmp_path/"imagej.tif"
    tifffile.imwrite(path,np.ones((120,160),np.uint8),imagej=True,
                     resolution=(2,4),resolutionunit="NONE",metadata={"unit":"um"})
    assert fpb.analyze(path).settings["embedded_pixel_sizes_um"]=={"imagej.tif":[.5,.25]}
    tifffile.imwrite(path,np.ones((120,160),np.uint8),resolution=(300,300),resolutionunit="INCH")
    assert not fpb.analyze(path).settings["embedded_pixel_sizes_um"]


def test_editors_drag_cancel_and_save(app,tmp_path):
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    w = fpb.launch()
    def drag(canvas,start,end):
        QTest.mousePress(canvas,Qt.LeftButton,pos=start)
        QTest.mouseMove(canvas,end,delay=12)
        QTest.mouseRelease(canvas,Qt.LeftButton,pos=end)
        ready(w)
    try:
        ready(w)
        w.steps[3].click()
        w.fields["mode"].setCurrentIndex(1)
        ready(w)
        dialog = w.dialogs["Annotations"]
        dialog.show()
        ready(w)
        if os.environ.get("FPB_CAPTURE"):
            assert dialog.grab().save(str(Path(os.environ["FPB_CAPTURE"])/(dialog.title+".png")))
        canvas = dialog.canvas
        app.processEvents()
        def point(key,handle=False):
            area = dict(canvas.targets)[key]
            pos = area.bottomRight() if handle else area.center()
            return (canvas.origin+pos*canvas.scale).toPoint()
        def destination(x,y,key="note"):
            area = dict(canvas.targets)[key]
            return (canvas.origin+canvas.scale*QPointF(
                canvas.image.width()*x+area.width()/2,
                canvas.image.height()*y+area.height()/2)).toPoint()
        from PySide6.QtCore import QPointF
        drag(canvas,point("note"),destination(.5,.5))
        assert all(.45<v<.55 for v in w.free_positions["note"])
        control,_ = dialog.corner_controls["note"]
        assert control.currentIndex()==-1
        if os.environ.get("FPB_CAPTURE"):
            assert dialog.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"annotation-center.png"))
        QTest.keyClick(control,Qt.Key_Home)
        ready(w)
        assert "note" not in w.free_positions
        assert control.currentText()=="Top left"
        drag(canvas,point("note"),destination(.95,.05))
        assert w.free_positions["note"][0]<1
        drag(canvas,point("note"),destination(.97,.03))
        assert w.free_positions["note"]==(1,0)
        assert w.fields["note_corner"].currentText()=="Top right"
        w.fields["snap"].setChecked(False)
        drag(canvas,point("bar"),destination(.5,.5,"bar"))
        assert .4<w.free_positions["bar"][0]<.6
        before = w.fields["annotation_size"].value()
        p = point("note",True)
        drag(canvas,p,p+QPoint(4,14))
        assert w.fields["annotation_size"].value()==before+7
        dialog.reject()
        ready(w)
        assert not w.free_positions and w.fields["snap"].isChecked()
        assert w.fields["annotation_size"].value()==before
        assert w.fields["note_corner"].currentText()=="Top left"
        dialog = w.dialogs["External labels"]
        dialog.show()
        ready(w)
        if os.environ.get("FPB_CAPTURE"):
            assert dialog.grab().save(str(Path(os.environ["FPB_CAPTURE"])/(dialog.title+".png")))
        canvas = dialog.canvas
        source = w.rows.item(0,0).text()
        assert source=="Control_S1" and w.rows.item(0,1).text()=="S1"
        QTest.mouseClick(canvas,Qt.LeftButton,pos=point(("subject",source)))
        assert dialog.text.text()=="S1"
        dialog.text.selectAll()
        QTest.keyClicks(dialog.text,"Subject one")
        ready(w)
        assert w.rows.item(0,1).text()=="Subject one"
        QTest.mouseClick(dialog.reset,Qt.LeftButton)
        ready(w)
        assert dialog.text.text()==w.rows.item(0,1).text()=="S1"
        QTest.mouseClick(canvas,Qt.LeftButton,pos=point(("channel","Nuclei")))
        assert "Nuclei" in dialog.kind.text()
        size = w.fields["channel"]
        assert (size.minimum(),size.maximum())==(6,96)
        assert w.fields["header_gap"].maximum()==200
        old = size.value()
        handle = point(("channel","Nuclei"),True)
        drag(canvas,handle,handle+QPoint(8,8))
        assert size.value()==old+int(2*round(8/canvas.scale)/4)
        size.setValue(old)
        ready(w)
        dialog.text.selectAll()
        QTest.keyClicks(dialog.text,"DNA")
        w.fields["channel_rotation"].setCurrentIndex(1)
        w.fields["subject_rotation"].setCurrentIndex(2)
        ready(w)
        QTest.mouseClick(dialog.ok,Qt.LeftButton)
        ready(w)
        assert "Nuclei" in w.result.ranges
        folder = w.result.export(tmp_path/"labels",**w.options)
        svg = (folder/"figure.svg").read_text(encoding="utf8")
        assert "rotate(-90)" in svg and "rotate(90)" in svg
        assert ">DNA</text>" in svg
        assert np.array_equal(Image.open(folder/"figure.png"),w.result.render(**w.options))
        spacing = w.dialogs["Spacing"]
        spacing.show()
        ready(w)
        if os.environ.get("FPB_CAPTURE"):
            assert spacing.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"Spacing.png"))
        old = w.gap.value()
        w.gap.setValue(old+10)
        spacing.reject()
        ready(w)
        assert w.gap.value()==old
    finally:
        w.close()


def test_quick_grid_balances_rows_and_restores_labels(app,tmp_path):
    w = fpb.launch()
    try:
        ready(w)
        original = w.result.selected.copy()
        w.channels.item(0,1).setText("7")
        ready(w)
        w.quick_grid()
        ready(w)
        assert w.pages.currentIndex()==3 and w.width_px.value()==180
        boxes = [box for name,box in w.preview.areas]
        assert len(boxes)==6
        assert boxes[0][1]==boxes[1][1]==boxes[2][1]<boxes[3][1]
        assert boxes[0][2]<boxes[1][0] and boxes[1][2]<boxes[2][0]
        assert w.result.measurements.group.nunique()==6
        assert w.result.ranges["Nuclei"][0]!=7
        w.next.click()
        ready(w)
        w.destination.setText(str(tmp_path/"quick"))
        w.next.click()
        ready(w)
        support = tmp_path/"quick"/"Supporting files"
        assert (support/"selection.csv").exists(),w.status.text()
        import pandas as pd
        assert pd.read_csv(support/"selection.csv").empty
        assert len(pd.read_csv(support/"section_selection.csv"))==6
        assert set(pd.read_csv(support/"manifest.csv").Grouping)=={"none"}
        assert not (support/"group_quantification.csv").exists()
        w.back.click()
        ready(w)
        w.back.click()
        ready(w)
        assert w.pages.currentIndex()==1
        assert w.result.measurements.group.nunique()==2
        assert w.result.selected==original and w.result.ranges["Nuclei"][0]==7
    finally:
        w.close()


@pytest.mark.skipif(not os.getenv("FPB_IMAGEJ_JAR"),reason="Needs ImageJ for the Java screenshot dataset")
def test_java_wizard_example(app,tmp_path):
    """Exercise the same folder, channel names and groups as FpbShots.java."""
    import subprocess
    from PySide6.QtTest import QTest
    source=Path(__file__).resolve().parents[2]/"docs/gui-screenshots/regenerate/DemoData.java"
    folder=tmp_path/"Demo_Experiment"
    subprocess.run(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2",
                    "-Xmx512m","-cp",os.environ["FPB_IMAGEJ_JAR"],str(source),str(folder)],
                   cwd=tmp_path,check=True,timeout=50,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    w=fpb.launch(folder)
    try:
        def shot(key):
            ready(w)
            if os.environ.get("FPB_CAPTURE"):
                assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/("java-"+key+".png")))
        w.resize(1857,968)
        shot("images")
        assert w.meta.rowCount()==12,w.status.text()
        assert w.channels.rowCount()==3
        QTest.mouseClick(w.steps[1],Qt.LeftButton)
        ready(w)
        for i,title in enumerate(("DAPI","Iba1","GFAP")):
            edit=w.channels.cellWidget(i,0)
            edit.selectAll()
            QTest.keyClicks(edit,title)
        shot("channels")
        QTest.mouseClick(w.steps[2],Qt.LeftButton)
        shot("choose")
        assert w.tabs.count()==2
        assert w.pick_view.y()>w.current_picks.geometry().bottom()
        assert w.rails[0].histogram.height()>80
        assert w.plot.height()>240
        assert "dashed line" in w.plot_label.text()
        # Nearby points can be closer than the hit radius. Pick the nearest.
        from PySide6.QtCore import QPointF
        from types import SimpleNamespace
        for x,y,name,channel,z in w.plot.points:
            hit = w.plot.near(SimpleNamespace(position=lambda:QPointF(x,y)))
            assert hit==(name,channel,z)
        from PySide6.QtWidgets import QPushButton
        assert list(w.result.ranges.values())==[(84,22074),(52,65535),(85,65535)]
        assert w.rails[0].histogram.bounds==pytest.approx((84/65535,22074/65535))
        for j in range(3):
            button=next(b for b in w.rails[j].findChildren(QPushButton) if b.text()=="Auto")
            QTest.mouseClick(button,Qt.LeftButton)
            ready(w)
        shot("locked")
        locked=[(137,14711),(107,63984),(145,42325)]
        assert list(w.result.ranges.values())==locked
        first=list(w.cards.names)
        QTest.mouseClick(w.tabs,Qt.LeftButton,pos=w.tabs.tabRect(1).center())
        shot("second")
        assert list(w.result.ranges.values())==locked
        picks=w.current_picks
        assert picks.item(0).text().splitlines()==["KO","M04 S1"]
        QTest.mouseClick(picks.viewport(),Qt.LeftButton,pos=picks.visualItemRect(picks.item(0)).center())
        ready(w)
        assert w.tabs.currentIndex()==0 and first==list(w.cards.names)
        QTest.mouseClick(w.tabs,Qt.LeftButton,pos=w.tabs.tabRect(1).center())
        ready(w)
        assert len(first)==len(w.cards.names)==6
        assert set(first).isdisjoint(w.cards.names)
        QTest.mouseClick(w.steps[3],Qt.LeftButton)
        shot("layout")
        assert w.proposals==w.result.selected==["KO_M04_S1.tif","WT_M02_S1.tif"]
        assert list(w.result.ranges.values())==locked
        assert w.plot.span==pytest.approx(1.88,abs=.005)
        assert w.rails[0].histogram.bounds==pytest.approx((137/65535,14711/65535))
        assert sum(w.rails[0].histogram.bins)==12*640*640
        assert w.pages.currentIndex()==3
        assert w.show_bar.isChecked() and w.length.text()=="50"
        assert list(w.result.ranges)==["DAPI","Iba1","GFAP"]
    finally:
        w.close()


@pytest.mark.parametrize("value,manual,quick",[
    (0,(0,1),(0,1)), (1000,(1000,1001),(999,1000)), (65535,(65534,65535),(65534,65535))])
def test_sparse_contrast(value,manual,quick):
    from FigurePanelBuilder.chooser import pooled
    plane=np.full((1,100,100),value,np.uint16)
    for outliers in (False,True):
        if outliers:
            plane[0,0,:2]=[0,65535]
        assert pooled({"field":plane},0).automatic==manual
        assert pooled({"field":plane},0,quick=True).automatic==quick


def test_suggested_subject_starts_on_first_section(app):
    images = {"C_M1_"+str(k):np.full((80,90),v,np.uint16)
              for k,v in enumerate((15,40,50),1)}
    w = fpb.launch(images)
    try:
        ready(w)
        assert w.proposals==["C_M1_1"]
        w.steps[2].click()
        ready(w)
        assert w.result.selected==["C_M1_1"]
        w.select_field("C_M1_3")
        ready(w)
        assert w.result.selected==["C_M1_3"]
        w.reset_choices()
        ready(w)
        assert w.result.selected==["C_M1_1"]
    finally:
        w.close()


def test_full_range_until_auto_is_chosen(app):
    from PySide6.QtWidgets import QPushButton
    a=np.arange(10000,dtype=np.uint16).reshape(100,100)
    a[0,0]=0
    a[-1,-1]=65535
    w=fpb.launch({"Field":a})
    try:
        ready(w)
        w.steps[2].click()
        ready(w)
        assert list(w.result.ranges.values())==[(0,65535)]
        original=w.result.measurements.copy()
        next(b for b in w.rails[0].findChildren(QPushButton) if b.text()=="Auto").click()
        ready(w)
        assert list(w.result.ranges.values())==[(9,9989)]
        original.loc[:,["low","high"]]=[9,9989]
        assert w.result.measurements.equals(original)
        rail=w.rails[0]
        for pair,expected in [(("bad","50"),(9,9989)),(("nan","50"),(9,9989)),
                              (("-10","70000"),(0,65535)),(("65535","65535"),(65534,65535))]:
            for edit,value in zip(rail.edits,pair):
                edit.setText(value)
            rail.edits[1].editingFinished.emit()
            ready(w)
            assert list(w.result.ranges.values())==[expected]
            assert tuple(float(edit.text()) for edit in rail.edits)==expected
    finally:
        w.close()


def test_group_scroll_keyboard_and_channel_focus(app):
    from PySide6.QtTest import QTest
    images = {f"{g}_M{i}_S1":np.full((2,64,72),i,np.uint16)
              for g in ("Control","Treated") for i in range(1,10)}
    w=fpb.launch(images)
    try:
        w.resize(895,615)
        ready(w)
        w.steps[2].click()
        ready(w)
        assert w.grid.rowCount()==9
        assert not w.tabs.tabIcon(0).isNull()
        w.grid.setFocus()
        QTest.keyClick(w.grid,Qt.Key_End)
        ready(w)
        assert "Control_M9_S1" in w.result.selected
        bar=w.grid.verticalScrollBar()
        assert bar.value()>0
        bar.setValue(0)
        w.tabs.setCurrentIndex(1)
        assert w.visible_group.text()=="Treated"
        w.visit_pick(w.current_picks.item(0))
        assert w.visible_group.text()=="Control"
        ready(w)
        assert bar.value()>0
        first=bar.value()
        QTest.mouseClick(w.tabs,Qt.LeftButton,pos=w.tabs.tabRect(1).center())
        ready(w)
        assert all(n.startswith("Treated") for n in w.cards.names)
        assert w.visible_group.text()=="Treated"
        QTest.keyClick(w.grid,Qt.Key_Home)
        ready(w)
        assert "Treated_M1_S1" in w.result.selected
        assert bar.value()==0
        QTest.mouseClick(w.tabs,Qt.LeftButton,pos=w.tabs.tabRect(0).center())
        ready(w)
        assert bar.value()==first
        assert w.grid.currentRow()==8
        QTest.keyClick(w.grid,Qt.Key_Up)
        ready(w)
        assert "Control_M8_S1" in w.result.selected
        QTest.mouseClick(w.rails[0].histogram,Qt.LeftButton)
        assert w.pick_view.currentIndex()==1 and w.rails[0].title_button.isChecked()
        w.rails[1].title_button.click()
        assert w.pick_view.currentIndex()==2 and not w.rails[0].title_button.isChecked()
        w.pick_view.setCurrentIndex(0)
        assert not any(r.title_button.isChecked() for r in w.rails)
    finally:
        w.close()


def test_manual_thumbnail_changes_current_picks(app):
    from PySide6.QtTest import QTest
    w = fpb.launch()
    try:
        ready(w)
        w.steps[2].click()
        ready(w)
        w.mode.setCurrentIndex(2)
        ready(w)
        for count in (3,2):
            point = w.grid.visualItemRect(w.grid.item(1,0)).center()
            point.setX(w.grid.columnViewportPosition(1)+w.grid.columnWidth(1)//2)
            QTest.mouseClick(w.grid.viewport(),Qt.LeftButton,pos=point)
            ready(w)
            assert w.current_picks.count()==count
            assert ("Control_S2" in w.result.selected)==(count==3)
            assert w.grid.cellWidget(1,1).selected==(count==3)
    finally:
        w.close()


def test_grayscale_formats_and_time_series(app,tmp_path):
    path = tmp_path/"images"
    path.mkdir()
    pixels = np.arange(100*100,dtype="uint8").reshape(100,100)
    for ext in ("png","bmp","jpg","gif"):
        Image.fromarray(pixels).save(path/("Mouse_A."+ext))
    movie = path/"Mouse_A.tif"
    tifffile.imwrite(movie,np.stack((pixels,255-pixels)),metadata={"axes":"TYX"},photometric="minisblack")
    w = fpb.launch(path)
    try:
        ready(w)
        assert w.result is not None,w.status.text()
        assert w.meta.rowCount()==5
        assert np.array_equal(w.base.images[movie.name][0],pixels)
        assert "first time point" in w.status.text()
        assert np.array_equal(w.base.images["Mouse_A.png"][0],pixels)
        assert np.array_equal(w.base.images["Mouse_A.gif"][0],pixels)
        assert w.base.settings["first_frame_only"]=={movie.name:2}
    finally:
        w.close()
    rgb = tmp_path/"merge.png"
    Image.new("RGB",(100,100),"blue").save(rgb)
    with pytest.raises(ValueError,match="grayscale"):
        fpb.analyze(rgb)


def test_container_series_reach_layout(app,tmp_path,monkeypatch):
    from FigurePanelBuilder import _bioformats
    path = tmp_path/"Mouse_A.czi"
    path.touch()
    def reader(file):
        assert file==path
        for i in range(2):
            yield i,2,np.full((3,2,120,160),100+i,dtype=np.uint16),dict(pixel=[.5,.25],frames=1)
    monkeypatch.setattr(_bioformats,"read_series",reader)
    w = fpb.launch(path)
    try:
        ready(w)
        assert w.base is not None,w.status.text()
        w.mode.setCurrentIndex(0)
        w.steps[3].click()
        ready(w)
        assert len(w.preview.areas)==2,w.status.text()
        assert w.result.selected==["Mouse_A.czi#series=1","Mouse_A.czi#series=2"]
        assert np.all(w.result.images[w.result.selected[1]]==101)
    finally:
        w.close()


@pytest.mark.skipif(not (os.environ.get("FIJI_HOME") or os.environ.get("BIOFORMATS_JAR")),
                    reason="optional Bio-Formats runtime")
def test_real_bioformats_bridge(tmp_path):
    from FigurePanelBuilder._bioformats import read_series
    pytest.importorskip("jpype")
    path = tmp_path/"series.ome.tif"
    data = np.arange(2*2*64*100,dtype="uint16").reshape(2,2,64,100)
    with tifffile.TiffWriter(path,ome=True) as writer:
        for i in range(2):
            writer.write(data+i,photometric="minisblack",metadata={"axes":"ZCYX",
                         "PhysicalSizeX":.44,"PhysicalSizeY":.22})
    series = list(read_series(path))
    assert len(series)==2
    for i,count,array,info in series:
        assert np.array_equal(array,data+i)
        assert info["pixel"]==[.44,.22]


def java_resave(project):
    """Have the released plugin open the XML and capture a fresh project."""
    import subprocess
    target=project.with_name("java-"+project.name)
    source=project.parent/"Resave.java"
    source.write_text("""
import fpb.ui.FigureProjectIO;
import java.io.File;
public class Resave {
    public static void main(String[] args) throws Exception {
        var context=FigureProjectIO.load(new File(args[0]),null);
        var snapshot=FigureProjectIO.capture(context);
        FigureProjectIO.save(snapshot,new File(args[1]));
    }
}
""","utf8")
    cp=os.pathsep.join([os.environ["FPB_PLUGIN"],os.environ["FPB_IMAGEJ_JAR"]])
    subprocess.run(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2",
        "-Xmx256m","-cp",cp,str(source),str(project),str(target)],cwd=project.parent,
        timeout=30,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return target


def test_new_folder_with_partial_metadata(app,tmp_path):
    data=np.arange(10000,dtype=np.uint16).reshape(100,100)
    tifffile.imwrite(tmp_path/"Control_S1.ome.tif",data,ome=True,
                     metadata={"axes":"YX","PhysicalSizeX":.5,"PhysicalSizeXUnit":"µm",
                               "PhysicalSizeY":.5,"PhysicalSizeYUnit":"µm"})
    tifffile.imwrite(tmp_path/"Drug_S1.tif",data)
    w=fpb.launch(tmp_path)
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        assert w.result is not None,w.status.text()
        first,second=w.result.selected
        assert w.options["pixel_size_um"]=={first:.5,second:None}
        assert w.show_bar.isChecked() and w.length.text()=="10"
        assert w.layout_image.info["omitted_bars"]=={second:"Missing pixel size"}
        w.steps[4].click()
        ready(w)
        assert second in w.bar_warning.toPlainText() and first not in w.bar_warning.toPlainText()
        if os.environ.get("FPB_CAPTURE"):
            w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"partial-metadata.png"))
        w.back.click()
        ready(w)
        w.show_bar.setChecked(False)
        ready(w)
        assert "omitted_bars" not in w.layout_image.info
        w.steps[4].click()
        ready(w)
        assert not w.bar_warning.isVisible()
    finally:
        w.close()


def test_fiji_partial_calibration_roundtrip(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from xml.etree import ElementTree
    folder=tmp_path/"images"
    folder.mkdir()
    for name in ("Control_S1.tif","Drug_S1.tif"):
        tifffile.imwrite(folder/name,np.arange(10000,dtype=np.uint16).reshape(100,100))
    project=tmp_path/"mixed.fpb.xml"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(project),"Fiji project (*.fpb.xml)"))
    w=fpb.launch(folder)
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        first,second=w.result.selected
        w.calibration[first]=(.5,.5)
        assert w.allow_partial_bars and w.show_bar.isChecked()
        assert w.length.text()=="100"
        assert set(w.layout_image.info["omitted_bars"])=={first,second}
        w.length.setText("10")
        w.changed()
        ready(w)
        assert w.layout_image.info["omitted_bars"]=={second:"Missing pixel size"}
        w.save_project_button.click()
        ready(w)
        assert project.exists(),w.status.text()
        if os.getenv("FPB_PLUGIN"):
            project=java_resave(project)
        monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
        w=open_another(w)
        w.steps[4].click()
        ready(w)
        assert w.show_bar.isChecked() and w.allow_partial_bars,w.status.text()
        assert w.pages.currentIndex()==4 and w.result is not None,w.status.text()
        assert w.bar_warning.isVisible() and second in w.bar_warning.toPlainText()
        assert first not in w.bar_warning.toPlainText()
        if os.environ.get("FPB_CAPTURE"):
            w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"fiji-mixed.png"))
        out=tmp_path/"mixed"
        w.destination.setText(str(out))
        w.build_button.click()
        ready(w)
        assert w.open_output.isEnabled(),w.status.text()
        assert sum(n.text=="10 um" for n in ElementTree.parse(out/"figure.svg").iter())==1
        assert json.loads((out/"settings.json").read_text("utf8"))["omitted_bars"]=={second:"Missing pixel size"}
    finally:
        w.close()


def test_open_fiji_project_and_roundtrip_xml(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from FigurePanelBuilder.projects import load_project_file,read_project
    project = Path(__file__).resolve().parents[2]/"src/test/resources/fixtures/desktop.fpb.xml"
    if not project.exists():
        pytest.skip("Fiji fixtures are present in the source repository")
    target = tmp_path/"edited.fpb.xml"
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(target),"Fiji project (*.fpb.xml)"))
    w = fpb.launch()
    try:
        ready(w)
        w=open_another(w)
        assert w.channel_indexes==[1,0],w.status.text()
        assert list(w.result.ranges)==["Marker","Nuclei"]
        assert w.result.ranges["Marker"]==(5,7900)
        assert w.dpi.value()==450 and w.width_px.value()==317
        assert not w.show_bar.isChecked()
        assert "Control_S3.tif" in w.result.selected
        assert w.orientations["Control_S3.tif"]=="rotate-right"
        assert w.headings["Control"][0]=="Vehicle"
        assert w.calibration_pair("Control_S3.tif")==(.5,.25)
        w.steps[3].click()
        ready(w)
        w.label_text["Marker"]="µ-signal"
        w.changed()
        ready(w)
        before = w.result.render(**w.options)
        w.save_project_button.click()
        ready(w)
        assert target.exists(),w.status.text()
        if os.getenv("FPB_PLUGIN"):
            target=java_resave(target)
        state = read_project(target)
        load_project_file(state,state["source"])
        assert state["options"]["design"]["label_text"]["Marker"]=="µ-signal"
        assert state["assignments"]=={"Control":1,"DrugA":1,"DrugB":2,"Wash":2}
        assert state["formats"]["png"] is False
        monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(target),""))
        w=open_another(w)
        assert np.array_equal(before,w.result.render(**w.options))
    finally:
        w.close()


def test_can_return_to_fix_empty_picks_and_invalid_scale(app):
    w = fpb.launch()
    try:
        ready(w)
        w.steps[2].click()
        ready(w)
        w.mode.setCurrentIndex(2)
        for i in range(w.picks.rowCount()):
            w.picks.item(i,0).setCheckState(Qt.Unchecked)
        ready(w)
        assert not w.current_picks.count()
        w.next.click()
        ready(w)
        assert w.pages.currentIndex()==2
        w.back.click()
        ready(w)
        w.next.click()
        ready(w)
        assert w.pages.currentIndex()==2
        w.reset_choices()
        ready(w)
        w.next.click()
        ready(w)
        w.allow_partial_bars=False
        w.pixel.clear()
        ready(w)
        assert w.result is None
        w.back.click()
        ready(w)
        assert w.pages.currentIndex()==2 and w.result is not None
        w.next.click()
        ready(w)
        assert w.pages.currentIndex()==3 and w.result is None
        w.pixel.setText("0.5")
        ready(w)
        assert w.result is not None
    finally:
        w.close()


def test_cancel_button_protects_a_loaded_project(app,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w = fpb.launch(fpb.demo())
    ready(w)
    answers = iter([QMessageBox.Cancel,QMessageBox.Close])
    monkeypatch.setattr(QMessageBox,"question",lambda *args:next(answers))
    w.cancel_button.click()
    assert w.isVisible() and w.result is not None
    w.cancel_button.click()
    assert not w.isVisible()


def test_imagej_tiff_colours_and_reserved_names(app,tmp_path):
    lut = np.zeros((2,3,256),np.uint8)
    lut[0,0,:] = np.arange(256)
    lut[1,1:,:] = np.arange(256)
    path = tmp_path/"G_S1.tif"
    tifffile.imwrite(path,np.arange(2*40*40,dtype=np.uint16).reshape(2,40,40),
                     imagej=True,metadata={"axes":"CYX","LUTs":list(lut),"mode":"composite"})
    w = fpb.launch(path)
    try:
        ready(w)
        assert w.options["colors"]==["#ff0000","#00ffff"]
        w.steps[1].click()
        ready(w)
        for bad in ("Merge","mErGe","c1"):
            w.channels.item(1,0).setText(bad)
            w.next.click()
            ready(w)
            assert w.pages.currentIndex()==1 and w.result is None
        w.channels.item(1,0).setText("Signal")
        w.next.click()
        ready(w)
        assert w.pages.currentIndex()==2 and list(w.result.ranges)==["C1","Signal"]
    finally:
        w.close()


def test_partial_scale_bar_export(app,tmp_path,monkeypatch):
    from xml.etree import ElementTree
    import pandas as pd
    from PySide6 import QtWidgets as W
    from PySide6.QtCore import QTimer
    w=fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        first,second=w.result.selected
        w.calibration[first]=(.4,.8)
        w.pixel.clear()
        ready(w)
        assert w.allow_partial_bars and w.layout_image.info["omitted_bars"]=={second:"Missing pixel size"}
        def toggle_policy():
            dialog=app.activeModalWidget()
            dialog.findChild(W.QCheckBox).click()
            if os.environ.get("FPB_CAPTURE"):
                dialog.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"partial-calibration.png"))
            next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Apply").click()
        QTimer.singleShot(30,toggle_policy)
        w.calibrate()
        ready(w)
        assert w.result is None and "Missing pixel size" in w.status.text()
        strict=tmp_path/"strict.fpb.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(strict),""))
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(strict),""))
        w.save_project_button.click()
        ready(w)
        w=open_another(w)
        assert not w.allow_partial_bars and w.result is None,w.status.text()
        QTimer.singleShot(30,toggle_policy)
        w.calibrate()
        ready(w)
        assert w.result is not None,w.status.text()
        assert w.layout_image.info["omitted_bars"]=={second:"Missing pixel size"}
        assert "1 of 2" in w.summary.text()
        project=tmp_path/"partial.fpb.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(project),""))
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(project),""))
        w.save_project_button.click()
        ready(w)
        w=open_another(w)
        assert w.allow_partial_bars and w.layout_image.info["omitted_bars"]=={second:"Missing pixel size"}
        w.next.click()
        ready(w)
        missing=tmp_path/"missing"
        w.destination.setText(str(missing))
        w.build_button.click()
        ready(w)
        assert w.open_output.isEnabled(),w.status.text()
        assert json.loads((missing/"settings.json").read_text("utf8"))["omitted_bars"]=={second:"Missing pixel size"}
        assert "Missing pixel size" in (missing/"manifest.csv").read_text("utf8")
        assert sum(node.text=="10 um" for node in ElementTree.parse(missing/"figure.svg").iter())==3
        w.back.click()
        ready(w)
        w.calibration[second]=(.001,.001)
        w.changed()
        ready(w)
        assert w.layout_image.info["omitted_bars"]=={second:"Bar does not fit"}
        w.steps[4].click()
        ready(w)
        w.resize(895,615)
        app.processEvents()
        assert w.bar_warning.isVisible() and second in w.bar_warning.toPlainText()
        if os.environ.get("FPB_CAPTURE"):
            w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"partial-bars.png"))
        output=tmp_path/"partial"
        w.destination.setText(str(output))
        w.build_button.click()
        ready(w)
        assert w.open_output.isEnabled(),w.status.text()
        assert second+" — Bar does not fit" in w.export_log.toPlainText()
        svg=ElementTree.parse(output/"figure.svg")
        assert sum(node.text=="10 um" for node in svg.iter())==3
        records=pd.read_csv(output/"manifest.csv")
        assert set(records[records.image==first].scale_bar)=={"Drawn"}
        assert set(records[records.image==second].scale_bar)=={"Bar does not fit"}
        assert json.loads((output/"settings.json").read_text("utf8"))["omitted_bars"]=={second:"Bar does not fit"}
        assert second+"  Bar does not fit" in (output/"Supporting files"/"methods.txt").read_text("utf8")
        w.back.click()
        ready(w)
        w.pixel.setText("0.5")
        w.calibration.pop(second)
        w.changed()
        ready(w)
        w.steps[4].click()
        ready(w)
        assert not w.bar_warning.isVisible() and not w.bar_warning.toPlainText()
    finally:
        w.close()


def test_caption_wider_than_image(app,tmp_path):
    from xml.etree import ElementTree
    from PySide6 import QtWidgets as W
    from PySide6.QtCore import QTimer
    from FigurePanelBuilder.layout import compose
    w=fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        # Same length and 10-pixel line as Fiji PanelWriterTest, within the desktop's cell-size range.
        length=1.23456789012345e-10
        w.width_px.setValue(100)
        w.fields["mode"].setCurrentIndex(0)
        w.pixel.setText(str(length/10))
        w.length.setText(str(length))
        ready(w)
        assert w.result is not None,w.status.text()
        omitted=dict.fromkeys(w.result.selected,"Caption does not fit")
        assert w.layout_image.info["omitted_bars"]==omitted
        seen=[]
        def inspect():
            dialog=app.activeModalWidget()
            grid=dialog.findChild(W.QTableWidget)
            seen.extend(grid.item(i,4).text() for i in range(grid.rowCount()))
            dialog.reject()
        QTimer.singleShot(30,inspect)
        w.calibrate()
        assert seen==["Does not fit"]*len(omitted)
        opts=dict(w.options)
        opts["width"]=opts.pop("panel_width")
        image,svg,_,_=compose(w.result,**opts)
        plain,_,_,_=compose(w.result,**dict(opts,scale_bar_um=None))
        assert np.array_equal(image,plain)
        with pytest.raises(ValueError,match="Scale label does not fit"):
            compose(w.result,**dict(opts,design=dict(opts["design"],allow_partial_bars=False)))
        w.steps[4].click()
        ready(w)
        assert "Caption does not fit" in w.bar_warning.toPlainText()
        if os.environ.get("FPB_CAPTURE"):
            w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"wide-caption.png"))
        out=tmp_path/"caption"
        w.destination.setText(str(out))
        w.build_button.click()
        ready(w)
        assert w.open_output.isEnabled(),w.status.text()
        assert json.loads((out/"settings.json").read_text("utf8"))["omitted_bars"]==omitted
        assert not any((node.text or "").endswith(" um") for node in ElementTree.parse(out/"figure.svg").iter())
        from FigurePanelBuilder.calibration import pixel_pair
        stacks=list(out.rglob("*_channels.tif"))
        assert len(stacks)==len(omitted)
        check_imagej_stacks(tmp_path,stacks,length/10)
        for path in stacks:
            with tifffile.TiffFile(path) as stack:
                assert stack.imagej_metadata["unit"]=="nm"
                np.testing.assert_allclose(pixel_pair(stack,0),[length/10]*2,rtol=1e-7,atol=0)
    finally:
        w.close()


def test_overview_scale_bar_boundaries():
    from FigurePanelBuilder.layout import overview_bar, overview_geometry
    assert overview_geometry((400,200),200,18)==(100,200,.6,5)
    assert overview_bar(200,.5,3.49,100,5) is None
    assert overview_bar(200,.5,3.5,100,5)==4
    assert overview_bar(200,.5,90,100,5)==90
    assert overview_bar(200,.5,90.5,100,5) is None


def test_mixed_calibration_sources(app):
    from PySide6.QtCore import QTimer
    from PySide6 import QtWidgets as W
    from PySide6.QtTest import QTest
    w=fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        first,second=w.result.selected
        w.base.settings["embedded_pixel_sizes_um"]={first:(.4,.8)}
        w.orientations[first]="rotate-left"
        w.pixel.clear()
        ready(w)
        assert w.layout_image.info["omitted_bars"]=={second:"Missing pixel size"}
        observed=[]
        def edit():
            dialog=app.activeModalWidget()
            try:
                grid=dialog.findChild(W.QTableWidget)
                apply=next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Apply")
                observed.extend(grid.item(i,3).text() for i in range(2))
                observed.extend(grid.item(i,4).text() for i in range(2))
                grid.item(1,1).setText("0.001")
                grid.item(1,2).setText("0.75")
                observed.append(grid.item(1,4).text())
                grid.item(1,2).setText("")
                grid.item(1,1).setText("0.25")
                QTest.mouseClick(apply,Qt.LeftButton)
                observed.extend([dialog.isVisible(),grid.currentColumn(),grid.item(1,3).text()])
                grid.item(1,2).setText("0.75")
                observed.append(grid.item(1,3).text())
                if os.environ.get("FPB_CAPTURE"):
                    dialog.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"calibration-mixed.png"))
                QTest.mouseClick(apply,Qt.LeftButton)
            finally:
                if dialog.isVisible():
                    dialog.reject()
        QTimer.singleShot(25,edit)
        w.calibrate()
        ready(w)
        assert observed==["0.4 × 0.8 · Embedded","Missing pixel size","17 px","Needs size","Does not fit",True,2,
                          "Enter two positive sizes","0.25 × 0.75 · Manual"]
        assert w.options["pixel_size_um"]=={first:.8,second:.25}
        assert w.calibration=={second:(.25,.75)}
        w.pixel.setText("0.6")
        ready(w)
        assert w.options["pixel_size_um"]=={first:.6,second:.25}
        cancelled=[]
        def cancel_edits():
            dialog=app.activeModalWidget()
            try:
                grid=dialog.findChild(W.QTableWidget)
                grid.setCurrentCell(1,2)
                QTest.keyClick(grid,Qt.Key_F2)
                field=grid.findChild(W.QLineEdit)
                field.selectAll()
                QTest.keyClicks(field,"-1")
                QTest.keyClick(field,Qt.Key_Return)
                QApplication.processEvents()
                QTest.mouseClick(next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Apply"),Qt.LeftButton)
                cancelled.append((grid.currentColumn(),grid.item(1,3).text()))
                grid.item(1,1).setText("")
                grid.item(1,2).setText("")
                cancelled.append(grid.item(1,3).text())
                QTest.mouseClick(next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Cancel"),Qt.LeftButton)
            finally:
                if dialog.isVisible():
                    dialog.reject()
        QTimer.singleShot(25,cancel_edits)
        w.calibrate()
        ready(w)
        assert cancelled==[(2,"Enter two positive sizes"),"0.6 × 0.6 · Shared"]
        assert w.calibration=={second:(.25,.75)}
        w.pixel.setText("invalid")
        ready(w)
        assert "positive pixel size" in w.status.text()
    finally:
        w.close()


def test_calibration_edits_only_selected_images(app):
    from PySide6.QtCore import QTimer
    from PySide6 import QtWidgets as W
    w = fpb.launch()
    try:
        ready(w)
        w.steps[3].click()
        ready(w)
        w.calibration["Control_S3"] = (1.,2.)
        displayed = []
        def edit():
            dialog = app.activeModalWidget()
            grid = dialog.findChild(W.QTableWidget)
            displayed.extend(grid.item(i,0).text() for i in range(grid.rowCount()))
            displayed.append(grid.item(0,3).text())
            if os.environ.get("FPB_CAPTURE"):
                dialog.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"Calibration.png"))
            grid.item(0,1).setText("0.25")
            grid.item(0,2).setText("0.5")
            next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Apply").click()
        QTimer.singleShot(25,edit)
        w.calibrate()
        ready(w)
        assert displayed==["Control / S1 — Control_S1","Treated / S2 — Treated_S2","0.5 × 0.5 · Shared"]
        assert w.calibration=={"Control_S3":(1.,2.),"Control_S1":(.25,.5)}
    finally:
        w.close()


def test_mixed_folder_choose_channels_and_exclude_flattened_copies(app,tmp_path):
    plane = np.arange(6400,dtype=np.uint16).reshape(80,80)
    tifffile.imwrite(tmp_path/"A_M1.tif",plane)
    tifffile.imwrite(tmp_path/"A_M1_RGB.tif",np.zeros((80,80,3),np.uint8),photometric="rgb")
    Image.new("RGB",(80,80),"blue").save(tmp_path/"A_M1_Merge.png")
    w = fpb.launch(tmp_path)
    try:
        ready(w)
        assert list(w.result.images)==["A_M1.tif"],w.status.text()
        assert w.screening.isVisible() and "Left out 2" in w.source_notice.text()
        tifffile.imwrite(tmp_path/"B_M2.tif",np.stack([plane,2*plane]),metadata={"axes":"CYX"},photometric="minisblack")
        w.load(tmp_path)
        ready(w)
        assert w.result is None and w.source_sets.isVisible()
        assert w.meta.rowCount()==0
        assert not w.image_count.text() and not w.roles
        assert not w.next.isEnabled()
        for key,name in [(2,"B_M2.tif"),(1,"A_M1.tif")]:
            index = w.source_sets.findData(key)
            w.source_sets.setCurrentIndex(index)
            w.source_sets.activated.emit(index)
            ready(w)
            assert list(w.result.images)==[name],w.status.text()
            assert len(w.result.ranges)==key
        w.channels.item(0,0).setText("DNA")
        ready(w)
        w.reload()
        ready(w)
        assert list(w.result.ranges)==["DNA"]
        w.load(None)
        ready(w)
        assert not w.screening.isVisible() and len(w.result.images)==6
    finally:
        w.close()


def test_rgb_copies_stay_separate_from_original_measurements(app,tmp_path):
    folder = tmp_path/"copies"
    folder.mkdir()
    plane = np.arange(80*80,dtype=np.uint8).reshape(80,80)
    rgb = np.stack([plane,255-plane,plane//2],axis=2)
    tifffile.imwrite(folder/"A_M1.tif",plane)
    tifffile.imwrite(folder/"A_RGB.tif",rgb,photometric="rgb")
    Image.fromarray(rgb).save(folder/"B_Merge.png")
    w = fpb.launch(folder)
    try:
        ready(w)
        assert list(w.result.images)==["A_M1.tif"]
        index = w.source_sets.findData(-1)
        w.source_sets.setCurrentIndex(index)
        w.source_sets.activated.emit(index)
        ready(w)
        assert list(w.result.ranges)==["Red","Green","Blue"]
        assert w.options["colors"]==["#ff0000","#00ff00","#0000ff"]
        assert set(w.result.images)=={"A_RGB.tif","B_Merge.png"}
        for planes in w.result.images.values():
            assert np.array_equal(planes,rgb.transpose(2,0,1))
        assert "Flattened RGB" in w.status.text()
        w.steps[4].click()
        ready(w)
        output = tmp_path/"output"
        w.destination.setText(str(output))
        w.next.click()
        ready(w)
        assert "flattened RGB" in (output/"Supporting files"/"methods.txt").read_text(encoding="utf8")
        assert "Flattened RGB" in (output/"measurements.csv").read_text(encoding="utf8")
    finally:
        w.close()


def test_four_channels_scroll_without_overlap(app):
    w = fpb.launch({"G_S1":np.arange(4*40*60,dtype=np.uint16).reshape(4,40,60)})
    try:
        ready(w)
        w.resize(895,615)
        w.steps[2].click()
        ready(w)
        assert len(w.rails)==4
        assert w.grid.horizontalScrollBar().maximum()==0
        assert w.grid.columnWidth(1)>=63
        assert w.grid.rowHeight(0)<=105
        for rail in w.rails:
            assert rail.histogram.geometry().bottom()<rail.sliders[0].geometry().top()
            assert rail.edits[0].geometry().bottom()<rail.height()
        assert w.rail_widget.height()>w.rail_widget.parentWidget().height()
        w.pick_view.setCurrentIndex(4)
        app.processEvents()
        assert w.channel_scroll.verticalScrollBar().value()>0
        assert w.rails[-1].title_button.isChecked()
        assert w.visible_group.isVisible()
        for size in [(1240,790),(895,615)]:
            w.resize(*size)
            app.processEvents()
            picks = w.current_picks
            assert picks.viewport().rect().contains(picks.visualItemRect(picks.item(0)))
            for field in (w.rails[-1].title_button,w.rails[-1].edits[1]):
                assert field.visibleRegion().contains(field.rect().center())
        capture(w,2)
    finally:
        w.close()


def test_new_source_restores_fiji_defaults(app):
    w = fpb.launch()
    try:
        ready(w)
        w.width_px.setValue(310)
        w.fields["mode"].setCurrentText("Custom")
        w.fields["custom"].setText("Old sample")
        w.dpi.setValue(600)
        w.scale_box.setCurrentIndex(2)
        w.formats["all_tiff"].setChecked(True)
        ready(w)
        w.load(None)
        ready(w)
        w.steps[3].click()
        ready(w)
        assert w.width_px.value()==220
        assert w.options["design"]["annotation"]=="{channel}"
        assert w.fields["custom"].text()=="{channel}"
        assert w.dpi.value()==300 and w.scale_box.currentIndex()==0
        assert not w.formats["all_tiff"].isChecked()
    finally:
        w.close()


def test_group_recovery_and_rapid_steps(app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit
    w = fpb.launch()
    try:
        ready(w)
        w.resize(895,615)
        w.meta.item(0,1).setText("control")
        QTest.mouseClick(w.steps[2], Qt.LeftButton)
        ready(w)
        assert w.pages.currentIndex()==0 and w.group_recovery.isVisible()
        assert "capitalisation" in w.status.text()
        assert w.meta.item(1,1).data(Qt.BackgroundRole) is not None
        if os.getenv("FPB_CAPTURE"):
            w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"group-recovery.png"))
        QTest.mouseClick(w.edit_groups, Qt.LeftButton)
        editor = QApplication.focusWidget()
        assert isinstance(editor,QLineEdit)
        editor.selectAll()
        QTest.keyClicks(editor,"Control")
        QTest.keyClick(editor,Qt.Key_Return)
        ready(w)
        assert not w.group_recovery.isVisible()
        w.meta.item(0,2).setText("")
        w.meta.item(1,3).setText("A")
        w.meta.item(5,4).setCheckState(Qt.Unchecked)
        QTest.mouseClick(w.one_group,Qt.LeftButton)
        ready(w)
        assert w.meta.item(0,2).text()=="Control_S1"
        assert w.meta.item(1,3).text()=="A"
        assert w.meta.item(5,1).text()=="Treated"
        assert w.meta.item(5,4).checkState()==Qt.Unchecked
        assert not w.group_recovery.isVisible()
        for last in (2,4,1,3,0):
            for index in (1,2,3,4,0,last):
                QTest.mouseClick(w.steps[index], Qt.LeftButton)
                QApplication.processEvents()
                assert w.pages.currentIndex()==index, w.status.text()
                assert w.pages.currentWidget().isVisible()
                assert [i for i,b in enumerate(w.steps) if b.isChecked()]==[index]
            ready(w)
            assert w.displayed_page==last, w.status.text()
            assert w.tabs.count()==1 and w.tabs.tabText(0)=="All images"
            if last==2:
                assert w.grid.rowCount()==5
    finally:
        w.close()


def test_invalid_edit_blocks_jump_then_recovers(app):
    from PySide6.QtTest import QTest
    w = fpb.launch()
    try:
        ready(w)
        group = w.meta.item(0,1)
        old = group.text()
        group.setText("")
        QTest.mouseClick(w.steps[3],Qt.LeftButton)
        ready(w)
        assert w.pages.currentIndex()==0 and w.steps[0].isChecked()
        assert "group and subject" in w.status.text()
        group.setText(old)
        QTest.mouseClick(w.steps[1],Qt.LeftButton)
        ready(w)
        w.channels.item(0,2).setText("0")
        w.next.click()
        ready(w)
        assert w.pages.currentIndex()==1
        w.channels.item(0,2).setText("60000")
        w.next.click()
        ready(w)
        assert w.pages.currentIndex()==2 and w.result is not None
        assert "next:" in w.suggestions.text()
        assert all(len(values)==3 for values in w.shortlists.values())
        w.resize(1240,790)
        app.processEvents()
        picks = w.current_picks
        assert picks.visualItemRect(picks.item(0)).top()==picks.visualItemRect(picks.item(1)).top()
        rail = w.rails[0]
        initial = rail.histogram.bounds
        rail.sliders[1].setValue(rail.precision//2)
        ready(w)
        assert rail.histogram.bounds!=initial
        assert rail.sliders[1].value()==rail.precision//2
        assert rail.fit_histogram.isChecked()
        assert rail.histogram.bounds[1]==pytest.approx(.5,abs=.01)
        before=rail.current_bounds
        total=sum(rail.histogram.bins)
        rail.fit_histogram.click()
        assert rail.histogram.bounds[1]==pytest.approx(rail.current_bounds[1]/65535)
        assert sum(rail.histogram.bins)==total and rail.current_bounds==before
    finally:
        w.close()


def test_fiji_quick_grid_preserves_original_groups(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    folder = tmp_path/"images"
    folder.mkdir()
    for i in range(4):
        tifffile.imwrite(folder/f"G_S{i}.tif",np.arange(256,dtype=np.uint16).reshape(16,16)+i)
    target = tmp_path/"grid.fpb.xml"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(target),"Fiji project (*.fpb.xml)"))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(target),""))
    w = fpb.launch(folder)
    try:
        ready(w)
        original = w.result.measurements.group.tolist()
        w.quick_grid()
        ready(w)
        w.length_menu.setEditText("12.3456789")
        ready(w)
        before = w.result.render(**w.options)
        w.save_project_button.click()
        ready(w)
        assert target.exists(),w.status.text()
        if os.getenv("FPB_PLUGIN"):
            target=java_resave(target)
        w=open_another(w)
        assert w.pages.currentIndex()==3 and w.grid_groups,w.status.text()
        assert w.length.text()=="12.3456789"
        assert np.array_equal(before,w.result.render(**w.options))
        w.back.click()
        ready(w)
        assert w.pages.currentIndex()==1 and w.result.measurements.group.tolist()==original
    finally:
        w.close()


def test_flash_folder_names(tmp_path):
    from types import SimpleNamespace
    import pandas as pd
    from FigurePanelBuilder.wizard_export import flash_folders,flash_segment
    groups=["A","a","A_2","../x","CON","..","x/y"]
    fields=list(range(len(groups)))
    result=SimpleNamespace(selected=fields,measurements=pd.DataFrame(dict(image=fields,group=groups)))
    paths=flash_folders(tmp_path,result)
    assert [p.name for p in paths.values()]==["A","a_2","A_2_2","..%2Fx","_CON",".%2E","x%2Fy"]
    assert all(p.resolve().parent==tmp_path.resolve()/"Individual Images" for p in paths.values())
    assert flash_segment("GFP/YFP 50%","Channel")=="GFP%2FYFP 50%25"


def test_pyflash_measurement(app,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    project=tmp_path/"Counts.fpb.json"
    monkeypatch.setattr(QFileDialog,"getSaveFileName",lambda *a:(str(project),""))
    monkeypatch.setattr(QFileDialog,"getOpenFileName",lambda *a:(str(project),""))
    source=fpb.demo()
    w=fpb.launch(source)
    try:
        ready(w)
        names=list(w.base.images)
        for i,key in enumerate(names):
            w.meta.item(i,1).setText("All")
            w.meta.item(i,2).setText(f"S{i}")
        ready(w)
        values=dict.fromkeys(names,1.)
        values[names[0]]=100.
        values[names[2]]=20.
        with pytest.raises(ValueError):
            w.set_measurement("Count",{})
        w.set_measurement("Count",values)
        w.figure_name="Counts"
        ready(w)
        w.steps[2].click()
        ready(w)
        assert w.result.selected==[names[2]],w.status.text()
        assert w.figure_destination(tmp_path)==tmp_path/"Figure Panels"/"Counts"
        assert w.result.settings["guiding_statistic"]=="Count"
        assert w.result.measurements.groupby("image").guiding_value.first().to_dict()==values
        limits=w.result.ranges.copy()
        w.save_project_button.click()
        ready(w)
        assert project.exists(),w.status.text()
        w.stat_source.setCurrentIndex(0)
        ready(w)
        assert "guiding_value" not in w.result.measurements
        w=open_another(w)
        assert w.stat_source.currentIndex()==2,w.status.text()
        assert w.measurement["values"]==values
        assert w.result.selected==[names[2]]
        assert w.result.ranges==limits and w.figure_name=="Counts"
        w.steps[4].click()
        ready(w)
        w.destination.setText(str(tmp_path))
        w.formats["records"].setChecked(False)
        w.build_button.click()
        ready(w)
        project=tmp_path/"Figure Panels"/"Counts"/"figure.fpb.json"
        assert project.exists(),w.status.text()
        w=open_another(w)
        assert w.pages.currentIndex()==4 and w.figure_name=="Counts"
        assert w.measurement["values"]==values
        assert w.result.selected==[names[2]] and w.result.ranges==limits
        assert not w.formats["records"].isChecked()
        w.formats["records"].setChecked(True)
        w.steps[2].click()
        ready(w)
        from FigurePanelBuilder.wizard_export import quantification
        assert len(quantification(w.result))==len(names)
        assert list(w.plot.scores)==["Count"]
        from FigurePanelBuilder.export_records import subject_records
        table,ranks=subject_records(w.result)
        assert len(table)==len(names) and set(table.ChannelName)=={"Count"}
        assert ranks["All","S2"]==(1,"S2")
        w.stat_source.setCurrentIndex(0)
        w.unguided=True
        w.mode.setCurrentIndex(2)
        ready(w)
        assert w.result.settings["unguided"] and not w.plot.isVisible()
        assert not w.proposals and not w.shortlists
        w.picks.item(0,0).setCheckState(Qt.Checked)
        ready(w)
        w.steps[4].click()
        ready(w)
        assert "group scores" not in w.files.text()
        if os.getenv("FPB_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["FPB_CAPTURE"])/"manual-export.png"))
        w.destination.setText(str(tmp_path/"manual"))
        w.next.click()
        ready(w)
        support=tmp_path/"manual"/"Supporting files"
        assert (support/"section_selection.csv").exists(),w.status.text()
        assert not (support/"group_quantification.csv").exists()
    finally:
        w.close()


def test_stop_loading_then_retry(app, monkeypatch):
    from threading import Event
    from FigurePanelBuilder import desktop
    entered, resume = Event(), Event()
    real = desktop._analyze

    def wait_for_click(*args, **kwargs):
        entered.set()
        assert resume.wait(10)
        return real(*args, **kwargs)

    w = desktop.launch()
    ready(w)
    monkeypatch.setattr(desktop, "_analyze", wait_for_click)
    w.load(None)
    try:
        assert entered.wait(10)
        assert w.cancel_button.text() == "Stop loading"
        w.cancel_button.click()
    finally:
        resume.set()
    ready(w)
    assert w.isVisible() and w.base is None and w.result is None
    assert "Loading stopped" in w.status.text()
    assert w.cancel_button.text() == "Close" and w.cancel_button.isEnabled()
    w.reload_button.click()
    ready(w)
    assert len(w.base.images) == 6
    w.close()


def test_drag_resolves_to_full_preview_and_histogram_is_display_only(app):
    w = fpb.launch()
    try:
        ready(w)
        w.go(2)
        ready(w)
        rail = w.rails[0]
        raw = rail.histogram.bins.copy()
        limits = dict(w.result.ranges)
        rail.log_counts.click()
        assert rail.histogram.logarithmic == rail.log_counts.isChecked()
        np.testing.assert_array_equal(rail.histogram.bins, raw)
        assert w.result.ranges == limits
        slider = rail.sliders[1]
        slider.setSliderDown(True)
        slider.setValue(rail.precision//2)
        ready(w)
        name = w.cards.names[0]
        assert max(w.cards.panels[name][0].size) == 112
        slider.setSliderDown(False)
        ready(w)
        assert max(w.cards.panels[name][0].size) == 160
        image = w.cards.panels[name][0]
        key = w.browser.composite.cache_info()
        assert w.browser.tile(w.result,w.options,name,[0],320) is image
        assert w.browser.composite.cache_info().hits == key.hits+1
        assert w.grid.cellWidget(w.grid.currentRow(),0).inspected
        w.mode.setCurrentIndex(2)
        ready(w)
        for i, name in enumerate(w.cards.names):
            assert w.grid.cellWidget(i,0).manual == (name in w.result.selected)
    finally:
        w.close()


def test_layout_drag_history_recovery_replay(app,tmp_path,monkeypatch):
    import pandas as pd
    from PySide6.QtCore import QRectF, QPointF
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPlainTextEdit
    from FigurePanelBuilder import history, desktop
    monkeypatch.setattr(history,"draft_dir",lambda:tmp_path/"Recovery")
    source=tmp_path/"images"
    source.mkdir()
    for name,array in fpb.demo().items():
        tifffile.imwrite(source/(name+".tif"),array,metadata={"axes":"CYX"})
    w = fpb.launch(source)
    other = None
    try:
        ready(w)
        w.go(3)
        ready(w)
        preview = w.preview
        preview.move_button.click()
        preview.zoom(2)

        def drag(a,b):
            p,q = [preview.mapFromScene(pt) for pt in (a,b)]
            QTest.mousePress(preview.viewport(),Qt.LeftButton,Qt.NoModifier,p)
            QTest.mouseMove(preview.viewport(),q)
            QTest.mouseRelease(preview.viewport(),Qt.LeftButton,Qt.NoModifier,q)
            ready(w)

        def centre(box):
            x,y,r,b = box
            return QPointF((x+r)/2,(y+b)/2)

        key, box = preview.controls["labels"][0]
        point = QRectF(*box).center()
        drag(point,point+QPointF(15,0))
        assert w.free_positions["label:"+":".join(key)] == (15,0)
        point = QRectF(*preview.controls["overlays"][0][1]).center()
        drag(point,point+QPointF(15,10))
        assert "note" in w.free_positions
        before = w.result.selected.copy()
        drag(centre(preview.panels[0][1]),centre(preview.panels[-1][1]))
        assert w.result.selected == before[::-1]
        w.undo_action.trigger()
        ready(w)
        assert w.result.selected == before
        w.redo_action.trigger()
        ready(w)
        assert w.result.selected == before[::-1]
        w.save_draft()
        assert w.draft_path.is_file()
        w.list_drafts()
        existing = desktop._windows.copy()
        w.recover_menu.actions()[0].trigger()
        ready(w)
        other, = desktop._windows-existing
        ready(other)
        expected = w.result.render(**w.options).tobytes()
        assert other.result.render(**other.options).tobytes()==expected
        other.show_python()
        code = other.code_dialog.findChild(QPlainTextEdit).toPlainText()
        context = {}
        exec(code,context)
        from FigurePanelBuilder import actions
        request = dict(action="replay",params=dict(source=str(source),state=context["settings"]))
        response = actions.dispatch(request,root=tmp_path)
        assert response["ok"],response
        assert list(response["result"]["selected"])==list(w.result.selected)
        request["params"]["state"]=dict(context["settings"],source=str(tmp_path.parent))
        assert not actions.dispatch(request,root=tmp_path)["ok"]
        pd.testing.assert_frame_equal(context["table"],w.result.measurements)
        assert context["figure"].tobytes()==expected
        tifffile.imwrite(next(source.glob("*.tif")),np.zeros((2,30,30),dtype="uint16"),metadata={"axes":"CYX"})
        with pytest.raises(ValueError,match="Source images changed"):
            exec(code,{})
    finally:
        if other:
            other.close()
        w.close()
    assert not list((tmp_path/"Recovery").glob("*.json"))


def test_progressive_folder_channels_and_pyramid(app,tmp_path,monkeypatch):
    import threading
    import FigurePanelBuilder.desktop as desktop
    from FigurePanelBuilder.sources import ordered_tiffs
    full = np.arange(256*256,dtype=np.uint16).reshape(256,256)
    for name in ("A_1","B_2","B_3"):
        with tifffile.TiffWriter(tmp_path/(name+".tif")) as writer:
            writer.write(full,subifds=1,metadata={"axes":"YX"})
            writer.write(np.zeros((64,64),dtype=np.uint16),subfiletype=1,metadata={"axes":"YX"})
    seen = []
    barrier = threading.Barrier(2)
    def read(path):
        if path.stem in ("A_1","B_2"):
            barrier.wait(5)
        yield path.stem
    assert list(ordered_tiffs(sorted(tmp_path.glob("*.tif")),read,lambda:None)) == ["A_1","B_2","B_3"]
    resume = threading.Event()
    original = desktop._analyze
    def measure(*args,**kwargs):
        overview = kwargs["overview"]
        def pause(name,array,order):
            seen.append(array.shape)
            overview(name,array,order)
            assert resume.wait(12)
        kwargs["overview"] = pause
        return original(*args,**kwargs)
    monkeypatch.setattr(desktop,"_analyze",measure)
    w = desktop.Window(tmp_path,first_page=True)
    assert w.pages.count()==1
    w.show()
    try:
        limit = time.monotonic()+10
        while not w.early_button.isVisible():
            app.processEvents()
            time.sleep(.01)
            assert time.monotonic()<limit,w.status.text()
        assert seen == [(64,64)] and w.base is None
        w.early_button.click()
        w.early_table.cellWidget(0,1).setText("Nuclei")
        w.stage_channels()
    finally:
        resume.set()
        ready(w)
    try:
        assert w.pages.count()==5
        assert list(w.result.ranges)==["Nuclei"]
        for plane in w.result.images.values():
            np.testing.assert_array_equal(plane[0],full)
        assert not w.early_button.isVisible()
    finally:
        w.close()

def test_inspect_without_selection_and_stop_projection(app):
    from PySide6.QtWidgets import QComboBox,QGraphicsView
    w=fpb.launch()
    try:
        ready(w)
        w.go(2)
        ready(w)
        picks=list(w.result.selected)
        w.enlarge.click()
        app.processEvents()
        section,channel=w.large_dialog.findChildren(QComboBox)
        section.setCurrentIndex(1)
        channel.setCurrentIndex(1)
        assert w.large_dialog.findChild(QGraphicsView).scene().items()
        w.large_dialog.close()
        assert list(w.result.selected)==picks
        w.go(0)
        ready(w)
        w.inspect.setChecked(True)
        assert w.inspector.isVisible() and w.preview.isVisible()
        w.projection.setCurrentIndex(1)
        w.projection.activated.emit(1)
        w.cancel_button.click()
        ready(w)
        assert w.projection.currentIndex()==0
        assert list(w.result.selected)==picks
        assert "Projection stopped" in w.status.text()
    finally:
        w.close()
