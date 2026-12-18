"""Qt desktop workflow. All measurements and exports use the public pipeline."""
from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import Event
from dataclasses import replace
from pathlib import Path
from functools import partial
from math import isfinite

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout, QFormLayout,
    QHeaderView, QSlider, QLabel, QStackedWidget, QLineEdit, QComboBox, QSpinBox,
    QTableWidget, QTableWidgetItem, QCheckBox, QFileDialog, QColorDialog,
    QGraphicsView, QGraphicsScene, QSplitter, QAbstractItemView, QScrollArea, QMessageBox,
)
from . import _analyze, demo, _rank_subjects, _rank_fields
from .metadata_page import MetadataPage
from .channel_page import ChannelPage
from .export_page import ExportPage
from .project_page import Projects
from .history import History
from .layout_page import LayoutPage
from .chooser import ChoicePage, prepare
from .layout import PALETTE, format_length
from .preview import Browser, first_look

STEPS = ("Images", "Channels", "Choose images", "Layout", "Export")
STYLE = """
QWidget { font-size: 14px; color: #183047; }
#window, QStackedWidget, QScrollArea { background: #f5f7fa; }
QLabel#brand { font-size: 20px; font-weight: 700; }
QLabel#heading { font-size: 18px; font-weight: 600; }
QLabel#muted { color: #50647b; }
QPushButton, QComboBox, QSpinBox, QLineEdit {
  padding: 4px 7px; border: 1px solid #c7d2df; border-radius: 5px;
  background: white; min-height: 19px; }
QPushButton:hover { background: #e6edf6; }
QPushButton:checked { border: 1px solid #166b77; background: #d9efed;
  color: #105e63; font-weight: 600; }
QPushButton#primary { background: #106b70; color: white; border-color: #106b70; }
QPushButton#primary:hover { background: #075359; }
QPushButton:disabled, QPushButton#primary:disabled { color: #8795a6; background: #e9edf2; border-color: #e0e6ec; }
QTableWidget { background: white; alternate-background-color: #f5f8fb;
  border: 1px solid #d6dfe9; gridline-color: #e5ebf0; }
QHeaderView::section { background: #e6edf4; padding: 7px; border: none; font-weight: 600; }
QAbstractItemView { selection-background-color: #d2ecea; selection-color: #0b383c; }
QGraphicsView { border: 1px solid #cbd5df; background: #e3e9ef; }
QCheckBox { spacing: 7px; }
QSplitter::handle { background: transparent; }
"""

def button(text, action, primary=False):
    b = QPushButton(text)
    b.clicked.connect(lambda: action())
    if primary:
        b.setObjectName("primary")
    return b


def label(text, kind="muted"):
    a = QLabel(text)
    a.setObjectName(kind)
    a.setTextFormat(Qt.PlainText)
    a.setWordWrap(True)
    return a


def combo(items):
    c = QComboBox()
    c.addItems(items)
    return c


def row(*widgets):
    layout = QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def table(*titles):
    t = QTableWidget(0, len(titles))
    t.setHorizontalHeaderLabels(titles)
    t.verticalHeader().hide()
    t.verticalHeader().setDefaultSectionSize(36)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.setMinimumHeight(145)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    return t


def cell(value, editable=True):
    item = QTableWidgetItem(str(value))
    item.setToolTip(str(value))
    if not editable:
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
    return item


class Preview(QGraphicsView):
    picked = Signal(str)
    oriented = Signal(str,str)
    panels = ()
    moving = None
    dropped = Signal(object, object, object)

    def target_at(self, pos):
        for key, bounds, panel in reversed(self.controls.get("overlays", [])):
            if QRectF(*bounds).adjusted(-2,-2,2,2).contains(pos):
                return key, bounds, panel
        for key, bounds in self.controls.get("labels", []):
            if QRectF(*bounds).contains(pos):
                return "label:" + ":".join(key), bounds, None
        for name,(x,y,r,b) in self.panels:
            if x <= pos.x() < r and y <= pos.y() < b:
                return "panel", (x,y,r-x,b-y), name


    def mouseMoveEvent(self,event):
        if self.moving:
            target, start = self.moving
            offset = self.mapToScene(event.position().toPoint())-start
            self.outline.setGeometry(self.mapFromScene(QRectF(*target[1]).translated(offset)).boundingRect())
            return
        super().mouseMoveEvent(event)
        self.turns.hide()
        if event.buttons() or not self.panels:
            return
        pos = self.mapToScene(event.position().toPoint())
        for name,(x,y,right,bottom) in self.panels:
            if x<=pos.x()<right and y<=pos.y()<bottom:
                anchor = self.mapFromScene(QPointF(right,y))
                self.hovered_name = name
                self.turns.move(max(0,min(anchor.x()-51,self.viewport().width()-48)),
                                max(0,min(anchor.y()+3,self.viewport().height()-48)))
                self.turns.show()
                self.turns.raise_()
                break

    def leaveEvent(self,event):
        self.turns.hide()
        super().leaveEvent(event)

    def scrollContentsBy(self,dx,dy):
        if hasattr(self,"turns"):
            self.turns.hide()
        super().scrollContentsBy(dx,dy)

    def turn_panel(self,action):
        self.turns.hide()
        self.oriented.emit(self.hovered_name,action)

    areas = ()

    def mousePressEvent(self, event):
        self.origin = event.position()
        if self.panels and event.button()==Qt.LeftButton and (
                self.move_button.isChecked() or event.modifiers() & Qt.ShiftModifier):
            start = self.mapToScene(event.position().toPoint())
            target = self.target_at(start)
            if target:
                self.moving = (target,start)
                self.turns.hide()
                self.outline.setGeometry(self.mapFromScene(QRectF(*target[1])).boundingRect())
                self.outline.show()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.moving and event.button()==Qt.LeftButton:
            target,start = self.moving
            self.moving = None
            self.outline.hide()
            end = self.mapToScene(event.position().toPoint())
            if (event.position()-self.origin).manhattanLength() >= 5:
                self.dropped.emit(target, end-start, end)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton and (event.position()-self.origin).manhattanLength() < 5:
            pos = self.mapToScene(event.position().toPoint())
            for name, (x, y, right, bottom) in self.areas:
                if x <= pos.x() <= right and y <= pos.y() <= bottom:
                    self.picked.emit(name)
                    break

    def __init__(self):
        super().__init__()
        from PySide6.QtWidgets import QRubberBand
        self.setScene(QGraphicsScene(self))
        self.controls = {}
        self.outline = QRubberBand(QRubberBand.Rectangle, self.viewport())
        self.move_button = QPushButton("Move")
        self.move_button.setCheckable(True)
        self.move_button.setToolTip("Drag an image onto another to swap rows. Drag labels, annotations or bars. Hold Shift for temporary move mode.")
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setToolTip("Ctrl + mouse wheel to zoom around the pointer. Drag to pan.")
        self.factor = 0
        from .chooser import orientation_icon
        self.setMouseTracking(True)
        self.turns = QWidget(self.viewport())
        self.turns.setFixedSize(48,48)
        self.turns.setObjectName("turns")
        self.turns.setStyleSheet("#turns { background:white; } #turns QPushButton { padding:0; min-width:0; min-height:0; }")
        self.turns.hide()
        for i,action in enumerate(("rotate-left","rotate-right","flip-horizontal","flip-vertical")):
            tool = button("",partial(self.turn_panel,action))
            tool.setParent(self.turns)
            tool.setIcon(orientation_icon(action))
            tool.setToolTip(action.replace("-"," ").capitalize())
            tool.setAccessibleName(tool.toolTip())
            tool.setCursor(Qt.PointingHandCursor)
            tool.setGeometry(3+22*(i%2),3+22*(i//2),20,20)

    def show_image(self, image):
        data = image.tobytes()
        qt = QImage(data, image.width, image.height, image.width*3, QImage.Format_RGB888)
        self.turns.hide()
        self.scene().clear()
        pixmap = QPixmap.fromImage(qt.copy())
        pixmap.setDevicePixelRatio(image.info.get("preview_scale",1))
        panel = self.scene().addPixmap(pixmap)
        panel.setTransformationMode(Qt.SmoothTransformation)
        self.setSceneRect(panel.boundingRect())
        self.zoom()

    def zoom(self, index=None):
        if index is not None:
            self.factor = (0, .5, 1, 1.5, 2)[index]
        self.resetTransform()
        if self.factor:
            self.scale(self.factor, self.factor)
        elif not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier and not self.sceneRect().isEmpty():
            cursor = event.position().toPoint()
            anchor = self.mapToScene(cursor)
            scale = self.transform().m11()*1.12**(event.angleDelta().y()/120)
            self.factor = int(min(4,max(.25,scale))*100+.5)/100
            self.zoom()
            delta = self.mapFromScene(anchor)-cursor
            for bar, offset in ((self.horizontalScrollBar(),delta.x()),
                                (self.verticalScrollBar(),delta.y())):
                bar.setValue(bar.value()+offset)
            self.zoom_box.setCurrentIndex(-1)
            self.zoom_box.setPlaceholderText(f"{self.factor:.0%}")
            event.accept()
        else:
            super().wheelEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "factor"):
            self.zoom()


class Window(MetadataPage, ChannelPage, ChoicePage, LayoutPage, ExportPage, Projects, History, QWidget):
    export_progress = Signal(str,int,int)
    reading = Signal(str, int, object, int, object)

    def __init__(self, source=None, *, defer_load=False, first_page=False):
        super().__init__()
        self.setObjectName("window")
        self.project_title("")
        self.setStyleSheet(STYLE)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.resize(1240, 790)
        self.setMinimumSize(870, 570)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="panels")
        self.job = self.base = self.result = self.source = None
        self.updating = False
        self.load_failed = False
        self.pending = False
        self.output_path = self.export_request = None
        self.idle = QTimer(self)
        self.idle.setInterval(45)
        self.idle.timeout.connect(self.warm_next)
        self.warming = None
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.poll)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.refresh)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)
        self.source_label = label("")
        self.source_label.setWordWrap(False)
        self.steps = [button(f"{i+1}   {s}", partial(self.go, i)) for i,s in enumerate(STEPS)]
        nav = QHBoxLayout()
        for step in self.steps:
            step.setCheckable(True)
            nav.addWidget(step, 1)
        self.full_screen = button("Full screen", self.toggle_fullscreen)
        nav.addWidget(self.full_screen)
        outer.addLayout(nav)
        self.split = split = QSplitter()
        split.setHandleWidth(15)
        outer.addWidget(split, 1)
        self.inspector = left = QWidget()
        view = QVBoxLayout(left)
        view.setContentsMargins(0,0,0,0)
        self.preview = Preview()
        self.displayed_page = None
        self.preview.picked.connect(self.preview_clicked)
        self.preview.oriented.connect(self.orient)
        self.preview.dropped.connect(self.move_element)
        self.view_title = label("", "heading")
        self.group_filter = combo(["All groups"])
        self.group_filter.setMaximumWidth(220)
        self.group_filter.currentIndexChanged.connect(self.navigate)
        self.focus_image = combo([])
        self.focus_image.setMaximumWidth(245)
        self.focus_image.currentIndexChanged.connect(self.focus_changed)
        view.addLayout(row(self.view_title, self.focus_image, self.group_filter))
        view.addWidget(self.preview, 1)
        self.summary = label("")
        zoom = combo(["Fit", "50%", "100%", "150%", "200%"])
        self.preview.zoom_box = zoom
        zoom.currentIndexChanged.connect(lambda i: self.preview.zoom(i) if i >= 0 else None)
        bar = QHBoxLayout()
        bar.addWidget(self.summary, 1)
        bar.addWidget(self.preview.move_button)
        bar.addWidget(QLabel("Zoom"))
        bar.addWidget(zoom)
        view.addLayout(bar)
        split.addWidget(left)
        self.pages = QStackedWidget()
        self.pages.setMinimumWidth(365)
        split.addWidget(self.pages)
        split.setSizes([785,415])
        split.setChildrenCollapsible(False)
        self.layout_fraction = .33
        split.splitterMoved.connect(self.track_layout_split)
        self.status = label("")
        self.back = button("Back", lambda: self.go(self.pages.currentIndex()-1))
        self.next = button("", self.forward, True)
        footer = QHBoxLayout()
        self.inspect = QCheckBox("Inspect images")
        self.inspect.toggled.connect(self.reflow)
        self.guide = button("Guide", self.page_help)
        self.guide.setShortcut("F1")
        self.pending_project = None
        self.relink_button = button("Locate original images…",self.relink_project)
        self.relink_button.hide()
        self.early_button = button("Set up channels…", self.edit_loading_channels)
        self.early_button.hide()
        self.early_edits = []
        self.early_dialog = None
        recovery = row(self.status,self.early_button,self.relink_button)
        recovery.setStretch(0,1)
        outer.addLayout(recovery)
        footer.addWidget(self.back)
        footer.addWidget(self.inspect)
        footer.addWidget(self.guide)
        self.build_history()
        footer.addWidget(self.edit_button)
        self.open_project_button = button("Open project…",self.open_project)
        self.save_project_button = button("Save project…",self.save_project)
        footer.addWidget(self.open_project_button)
        footer.addWidget(self.save_project_button)
        footer.addStretch()
        footer.addWidget(self.source_label)
        self.load_stop = None
        self.cancel_button = button("Close",self.request_close)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.next)
        outer.addLayout(footer)
        self.build_metadata()
        if first_page:
            self.steps[0].setChecked(True)
            self.inspector.hide()
            self.status.setText("Opening images…")
            self.next.setText("Next: Channels")
            self.setEnabled(False)
            QTimer.singleShot(0,partial(self.finish_pages,source,defer_load))
        else:
            self.finish_pages(source,defer_load)

    def finish_pages(self,source,defer_load):
        self.build_channels()
        self.build_chooser()
        self.build_layout()
        self.build_export()
        self.setEnabled(True)
        self.reading.connect(self.show_progress)
        for t in (self.meta, self.picks, self.channels, self.rows):
            t.currentCellChanged.connect(self.navigate)
        self.picks.cellClicked.connect(self.choose_row)
        self.go(0)
        if not defer_load:
            self.load(source)

    def page(self, title, hint):
        wrapper = QScrollArea()
        wrapper.setWidgetResizable(True)
        wrapper.setFrameShape(QScrollArea.NoFrame)
        page = QWidget()
        page.setObjectName("window")
        box = QVBoxLayout(page)
        box.setContentsMargins(3,4,6,4)
        box.setSpacing(6)
        if title:
            box.addWidget(label(title, "heading"))
        if hint:
            box.addWidget(label(hint))
        wrapper.setWidget(page)
        self.pages.addWidget(wrapper)
        return box

    def page_help(self):
        anchors = ("1-choose-images-and-assign-labels", "2-choose-channels-and-colours",
                   "3-compare-sections-and-choose-the-images-to-show",
                   "4-arrange-groups-label-panels-and-calibrate-scale-bars",
                   "5-export-the-figure-or-save-measurements")
        QDesktopServices.openUrl(QUrl("https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Desktop.md#"
                                     + anchors[self.pages.currentIndex()]))

    def number(self, low, high, value):
        spin = QSpinBox()
        spin.setRange(low,high)
        spin.setValue(value)
        spin.valueChanged.connect(self.changed)
        return spin

    def go(self, index):
        index = min(4,max(0,index))
        self.export_request = None
        current = self.pages.currentIndex()
        if index>current and not self.updating:
            try:
                if self.base is None or self.load_failed:
                    raise ValueError("Open images or use the demo before continuing.")
                included = self.included_names()
                if not included:
                    raise ValueError("Tick at least one source in Images.")
                if not self.grid_groups:
                    problem = self.check_groups()
                    if problem:
                        raise ValueError(problem)
                if index>=2:
                    self.updating = True
                    try:
                        candidate,_ = self.snapshot(validating=index)
                    finally:
                        self.updating = False
                    if index>=3 and not candidate.selected:
                        raise ValueError("Choose at least one image before arranging the figure.")
            except Exception as exc:
                for i,step in enumerate(self.steps):
                    step.setChecked(i==current)
                self.error(exc)
                return
        if getattr(self,"grid_groups",None) and index<3:
            if index==2:
                index = 1
            self.exit_grid()
        if current<3<=index:
            self.result = None
        self.pages.setCurrentIndex(index)
        self.inspect.setVisible(index in (0,1))
        self.reflow()
        self.preview.move_button.setVisible(index == 3)
        self.focus_image.setVisible(index == 0)
        self.group_filter.setVisible(index == 2)
        if not self.updating:
            self.navigate()
        for i,step in enumerate(self.steps):
            step.setChecked(index == i)
        self.back.setEnabled(index > 0)
        self.next.setEnabled(not self.job or not self.job[2])
        self.next.setText("Build figure" if index == 4 else "Next: " + STEPS[index+1])

    def reflow(self, *_):
        early = self.pages.currentIndex() in (0,1)
        self.inspector.setVisible(self.pages.currentIndex() not in (2,4) and (not early or self.inspect.isChecked()))
        self.range_controls.setVisible(self.inspect.isChecked())
        for j in (1,2):
            self.channels.setColumnHidden(j, True)
        if early:
            self.split.insertWidget(0, self.pages)
            self.split.setSizes([max(665, self.width()-360), 330])
        else:
            self.split.insertWidget(0, self.inspector)
            self.size_layout_split()

    def track_layout_split(self, *_):
        if self.pages.currentIndex()==3:
            widths = self.split.sizes()
            if sum(widths):
                self.layout_fraction = widths[1]/sum(widths)

    def size_layout_split(self):
        available = self.split.width()-self.split.handleWidth()
        width = max(380,round(available*self.layout_fraction))
        self.split.setSizes([max(1,available-width),width])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,"layout_fraction") and self.pages.currentIndex()==3:
            self.size_layout_split()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized() if self.was_maximized else self.showNormal()
            self.full_screen.setText("Full screen")
        else:
            self.was_maximized = self.isMaximized()
            self.showFullScreen()
            self.full_screen.setText("Exit full screen")

    def keyPressEvent(self, event):
        if event.key()==Qt.Key_Escape and self.isFullScreen():
            self.toggle_fullscreen()
        else:
            super().keyPressEvent(event)

    def forward(self):
        if self.pages.currentIndex() == 4:
            self.export()
        else:
            self.go(self.pages.currentIndex()+1)

    def open_file(self):
        from .sources import FILTER
        name = QFileDialog.getOpenFileName(self,"Open image","",FILTER)[0]
        if name:
            self.load(Path(name))

    def open_folder(self):
        name = QFileDialog.getExistingDirectory(self,"Open an image folder")
        if name:
            self.load(Path(name))

    def source_changed(self):
        if not self.updating:
            self.status.setText("Reload to apply the new axes or depth projection.")
            self.result = None
            self.debounce.stop()
            self.pending = True if self.job else False

    def apply_projection(self, *_):
        if self.updating or self.base is None or self.load_failed:
            return
        if self.job:
            if not self.job[2]:
                self.pending_projection = True
            return
        if self.active_input[0]!=self.axes.currentText():
            self.error("Reload the images after changing their axes.")
            return
        index = self.projection.currentIndex()
        if index==self.active_input[1]:
            if self.result is None:
                self.refresh()
            return
        from .project_page import PROJECTIONS
        source = self.source
        names = tuple(self.base.images)
        axes = self.active_input[0]
        recursive = self.recursive.isChecked()
        state = self.project_state()
        # Preserve channel edits made immediately before choosing the projection.
        state["options"] = dict(state["options"],merge=self.merge.isChecked())
        self.debounce.stop()

        stop = self.load_stop = Event()
        self.cancel_button.setText("Stop projection")
        def checkpoint():
            if stop.is_set():
                raise CancelledError()

        def read():
            return _analyze(demo() if source is None else source, recursive=recursive, checkpoint=checkpoint,
                            axes=None if source is None or axes=="Auto" else axes,
                            channels=["Nuclei","Signal"] if source is None else None,
                            source_names=names, desktop=True, percentiles=(0,100),
                            projection=PROJECTIONS[index])

        def accept(result):
            if tuple(result.images)!=names or len(result.ranges)!=len(self.base.ranges):
                raise ValueError("The source images or channels changed. Reload them on Images.")
            self.reload_state = state
            self.loaded(source,True,result)

        self.projection_in_progress = True
        self.start(read,accept,"Applying depth projection…")

    def reload(self):
        if self.job:
            return
        if self.load_failed and self.folder.text().strip():
            self.load_typed_folder()
            return
        self.load(self.source, reload=True)

    def warm_next(self):
        # Queue at most one plane ahead so a click can always take priority.
        if self.job or self.debounce.isActive() or self.warming and not self.warming.done():
            return
        item = next(self.to_warm, None)
        if item is None:
            self.idle.stop()
        else:
            self.warming = self.pool.submit(self.browser.sample, *item, 320)

    def show_progress(self, name, count, image, channels, token):
        if not self.load_failed or not self.job or token is not self.load_stop or token.is_set():
            return
        if image is not None:
            self.early_count = channels
            self.early_button.setVisible(self.source is not None and self.reload_state is None)
            self.preview.show_image(image)
            self.view_title.setText("First image · temporary contrast")
            self.summary.setText(name)
        if count==0:
            self.status.setText("Pyramid preview. Reading full-resolution pixels for measurement…")
            return
        self.status.setText(f"Measuring image {count} · {name} · computing shared limits")

    def load(self, source, reload=False, report=None):
        if self.job:
            self.status.setText("Wait for the current preview to finish.")
            return
        if not reload and source is None:
            self.updating = True
            self.axes.setCurrentIndex(0)
            self.updating = False
        example = source is None
        axes = self.axes.currentText()
        projection = ("max","mean","sum","first")[self.projection.currentIndex()]
        recursive = self.recursive.isChecked()
        folder = isinstance(source,(str,Path)) and Path(source).is_dir()
        if report is None:
            self.screening.hide()
            if not folder:
                self.active_set = None
        else:
            self.active_set = self.source_sets.currentData()
            self.source_notice.setText("Showing flattened RGB colour copies only." if self.active_set==-1 else self.screening_text)
        chosen = report[0][self.active_set] if report else None
        self.early_edits = []
        if self.early_dialog is not None:
            self.early_dialog.close()
            self.early_dialog.deleteLater()
            self.early_dialog = None
        stop = Event()
        def checkpoint():
            if stop.is_set():
                raise CancelledError()

        def read():
            def progress(name, planes, count):
                checkpoint()
                self.reading.emit(name,count,first_look(planes) if count==1 else None,len(planes),stop)
            def overview(name,array,order):
                from . import _project
                checkpoint()
                try:
                    planes = _project(array,order,projection)
                except ValueError:
                    return
                self.reading.emit(name,0,first_look(planes),len(planes),stop)
            return _analyze(demo() if example else source, progress=progress, recursive=recursive, desktop=True, source_names=chosen,
                           checkpoint=checkpoint, overview=overview,
                           axes=None if example or axes == "Auto" else axes,
                           channels=["Nuclei","Signal"] if example else None,
                           percentiles=(0,100), projection=projection)
        if report is None or not reload:
            self.reload_state = (self.project_state() if reload and self.base is not None
                                 and hasattr(self,"options") and not self.load_failed else None)
        self.debounce.stop()
        self.export_request = None
        self.result = None
        self.source = source
        if not reload:
            self.project_title("")
        self.folder.setText(str(source) if isinstance(source,(str,Path)) else "")
        self.reload_button.setText("Reload")
        self.idle.stop()
        self.preview.scene().clear()
        self.preview.areas = ()
        self.preview.panels = ()
        self.preview.turns.hide()
        self.view_title.clear()
        self.summary.clear()
        self.load_failed = True
        self.load_stop = stop
        self.cancel_button.setText("Stop loading")
        if folder and report is None:
            from .sources import inspect_folder
            self.start(partial(inspect_folder,source,recursive,None if axes=="Auto" else axes, checkpoint),
                       partial(self.choose_sources,source,reload),"Checking image types…")
            return
        self.start(read, partial(self.loaded,source,reload), "Reading images…")

    def loaded(self, source, reload, result, restore=False):
        self.updating = True
        previous = {self.meta.item(i,0).text(): [self.meta.item(i,j).text() for j in (1,2,3)]
                    + [self.meta.item(i,4).checkState()==Qt.Checked]
                    for i in range(self.meta.rowCount())} if reload else {}
        self.rows.setRowCount(0)
        self.grid_groups = {}
        self.grid_previous = None
        self.source = source
        self.reset_history()
        self.base = result
        self.orientations.clear()
        self.overrides.clear()
        self.cards = None
        self.rail_signature = None
        self.reset_group_views()
        self.channel_key = (tuple(range(len(result.ranges))), ())
        self.browser = Browser(result.images)
        self.to_warm = ((name, i) for name, planes in result.images.items()
                        if max(planes.shape[1:]) > 320 for i in range(len(planes)))
        if len(result.images) * len(result.ranges) <= 96:
            self.idle.start()
        self.focus_image.clear()
        self.focus_image.addItems(list(result.images))
        self.group_filter.clear()
        self.group_filter.addItem("All groups")
        self.load_failed = False
        self.result = None
        self.active_input = (self.axes.currentText(), self.projection.currentIndex())
        example = source is None
        self.source_label.setText("Synthetic demo" if example else
            ("Array collection" if isinstance(source,dict) else Path(source).name))
        self.source_label.setMaximumWidth(260)
        self.source_label.setMinimumWidth(0)
        self.source_label.setSizePolicy(self.source_label.sizePolicy().Policy.Preferred,
                                        self.source_label.sizePolicy().Policy.Preferred)
        self.source_label.setToolTip(str(source) if isinstance(source, (str, Path)) else self.source_label.text())
        names = list(result.images)
        self.order = names.copy()
        self.reset_layout()
        self.dpi.setValue(300)
        self.scale_box.setCurrentIndex(0)
        for key,box in self.formats.items():
            box.setChecked(not key.startswith("all_"))
        self.captions = dict(zip(names,names))
        self.meta.setRowCount(len(names))
        self.picks.setRowCount(len(names))
        for i,rec in enumerate(result.measurements.drop_duplicates("image").itertuples()):
            for j,v in enumerate((rec.image,rec.group,rec.subject)):
                if j and rec.image in previous:
                    v = previous[rec.image][j-1]
                self.meta.setItem(i,j,cell(v, j!=0))
            item = cell(rec.image,False)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.picks.setItem(i,0,item)
            self.picks.setItem(i,1,cell(rec.group,False))
            values = result.measurements.loc[result.measurements.image==rec.image,"brightest_mean"]
            self.picks.setItem(i,2,cell(" / ".join(f"{v:.2f}" for v in values),False))
        self.init_metadata(previous, reload)
        measurement = self.measurement if reload and self.stat_source.currentIndex()==2 else None
        if not reload:
            self.flash_export = False
            self.ranking.setCurrentIndex(0)
        figure_name = self.figure_name if reload else ""
        self.init_channels()
        self.apply_early_channels()
        if measurement and set(measurement["values"])==set(self.base.images):
            self.set_measurement(measurement["column"],measurement["values"])
        self.figure_name = figure_name
        for t in (self.meta, self.channels, self.picks):
            t.setCurrentCell(0,0)
        self.reset_limits()
        self.mode.setCurrentIndex(1)
        self.merge.setChecked(True)
        self.merge.setEnabled(len(result.ranges)>1)
        self.pixel.setText("0.5" if example else "")
        embedded = result.settings.get("embedded_pixel_sizes_um",{})
        calibrated = [n for n in names if n in embedded]
        self.pixel.setPlaceholderText("Embedded metadata" if calibrated else "e.g. 0.5")
        if calibrated:
            shortest = min(result.images[n].shape[2]*embedded[n][0] for n in calibrated)
            length = next((v for v in (50,20,10,5,2,1,.5,.2,.1) if v<=shortest*.3),shortest*.2)
            self.length.setText(format_length(length))
        else:
            self.length.setText("10" if example else "100")
        self.show_bar.setChecked(True)
        self.reset_export_report()
        self.destination.clear()
        if restore:
            return
        previous_state = getattr(self,"reload_state",None)
        self.reload_state = None
        if (previous_state and set(previous_state["order"])==set(result.images)
                and len(previous_state["channels"])==len(result.ranges)):
            self.apply_controls(previous_state,reset_ranges=True)
        self.updating = False
        self.refresh()

    def color(self,j,value):
        swatch = self.channels.cellWidget(j,3)
        if swatch is None:
            swatch = button("",partial(self.pick_color,j))
            self.channels.setCellWidget(j,3,swatch)
        swatch.setProperty("rgb",value)
        swatch.setToolTip(value)
        swatch.setAccessibleName("Change channel colour")
        swatch.setStyleSheet(f"background:{value}; margin:4px 9px; padding:0; min-height:12px;")
        self.sync_palette(j,value)

    def pick_color(self,j):
        from PySide6.QtGui import QColor
        c = QColorDialog.getColor(QColor(self.channels.cellWidget(j,3).property("rgb")),self)
        if c.isValid():
            self.color(j,c.name())
            self.changed()

    def adjust_limit(self, column, position):
        if self.updating or self.base is None or not hasattr(self, "slider_scale"):
            return
        row = self.inspected_channel(self.channels.currentRow())
        if row<0 or row!=self.slider_channel:
            return
        start, step = self.slider_scale
        other = self.sliders[2-column].value()
        value = min(position, other-1) if column == 1 else max(position, other+1)
        slider = self.sliders[column-1]
        slider.blockSignals(True)
        slider.setValue(value)
        slider.blockSignals(False)
        self.channels.item(row, column).setText(f"{start + step*value:.12g}")

    def sync_limits(self, row):
        row=self.inspected_channel(row)
        self.range_controls.setEnabled(row>=0)
        self.slider_channel=row
        for i,edit in enumerate(self.limit_edits,1):
            text=self.channels.item(row,i).text() if row>=0 else ""
            if edit.text()!=text:
                edit.setText(text)
        if row<0:
            self.contrast_title.setText("Enable a channel to adjust its display.")
            return
        lo, hi = list(self.base.ranges.values())[row]
        low, high = [float(self.channels.item(row,c).text()) for c in (1,2)]
        start = min(0, lo, low)
        end = max(hi + .25*(hi-lo), high)
        step = (end-start)/1000
        self.slider_scale = start, step
        self.contrast_title.setText("Adjust " + self.channels.item(row,0).text())
        for slider, v in zip(self.sliders,(low, high)):
            slider.blockSignals(True)
            slider.setValue(round((v-start)/step))
            slider.blockSignals(False)

    def reset_limits(self):
        if self.base is None:
            return
        for i,(lo,hi) in enumerate(self.base.ranges.values()):
            self.channels.setItem(i,1,cell(f"{lo:.12g}"))
            self.channels.setItem(i,2,cell(f"{hi:.12g}"))

    def move_row(self,delta):
        i = self.rows.currentRow()
        j = i+delta
        if i<0 or not 0<=j<self.rows.rowCount():
            return
        a,b = (self.order.index(self.rows.item(k,0).text()) for k in (i,j))
        self.order[a],self.order[b] = self.order[b],self.order[a]
        self.updating = True
        left, right = (self.rows.item(k,2).text() for k in (i,j))
        if left != right:
            self.assignments[left], self.assignments[right] = self.assignments[right], self.assignments[left]
        for col in range(4):
            first = self.rows.takeItem(i,col)
            self.rows.setItem(i,col,self.rows.takeItem(j,col))
            self.rows.setItem(j,col,first)
        self.rows.selectRow(j)
        self.updating = False
        self.changed()

    def focus_changed(self, index):
        if not self.updating and index >= 0:
            self.meta.setCurrentCell(index, 0)

    def navigate(self, *_):
        if self.updating or self.base is None or self.load_failed:
            return
        if self.pages.currentIndex() == 0 and self.meta.currentRow() >= 0:
            self.focus_image.setCurrentIndex(self.meta.currentRow())
        if self.job and self.job[2]:
            return
        if self.pages.currentIndex() == 1 and self.channels.currentRow() >= 0:
            try:
                self.sync_limits(self.channels.currentRow())
            except ValueError:
                pass  # snapshot reports invalid numeric edits
        self.debounce.start(0)

    def choose_row(self, row, column):
        if self.mode.currentIndex() != 2:
            self.select_field(self.picks.item(row,0).text())

    def preview_clicked(self, name):
        if self.load_failed or self.job and self.job[2] or self.pages.currentIndex() != self.displayed_page:
            return
        page = self.pages.currentIndex()
        if page == 1:
            self.meta.setCurrentCell(list(self.base.images).index(name), 0)
            self.go(0)
        elif page == 2:
            i = list(self.base.images).index(name)
            item = self.picks.item(i,0)
            self.mode.setCurrentIndex(2)
            self.picks.setCurrentCell(i,0)
            item.setCheckState(Qt.Unchecked if item.checkState()==Qt.Checked else Qt.Checked)
            self.changed()
        elif page == 3:
            for i in range(self.rows.rowCount()):
                if self.rows.item(i,0).text() == name:
                    self.rows.setCurrentCell(i,0)
                    break

    def dragging_limits(self):
        return any(slider.isSliderDown() for slider in self.sliders) or any(
            slider.isSliderDown() for rail in getattr(self, "rails", ()) for slider in rail.sliders)

    def finish_drag(self):
        if not self.updating:
            self.result = None
            self.debounce.start(0)

    def changed(self,*_):
        if not self.updating:
            if hasattr(self,"export_log") and not self.export_log.isHidden():
                self.reset_export_report()
            self.export_request = None
            self.result = None
            if self.dragging_limits():
                if not self.debounce.isActive():
                    self.debounce.start(33)
            else:
                self.debounce.start(90)

    def snapshot(self,validating=None):
        if self.active_input != (self.axes.currentText(),self.projection.currentIndex()):
            raise ValueError("Reload the images to apply the axes or depth change.")
        included = set(self.included_names())
        if not included:
            raise ValueError("Tick at least one source in Images.")
        if not self.grid_groups:
            problem = self.check_groups()
            if problem:
                raise ValueError(problem)
        data = self.base.measurements.copy()
        data["section"] = ""
        for i,name in enumerate(self.base.images):
            self.picks.setRowHidden(i, name not in included)
            if name not in included:
                continue
            data.loc[data.image==name,"section"] = self.meta.item(i,3).text().strip()
            group,subject = [self.meta.item(i,j).text().strip() for j in (1,2)]
            if self.grid_groups:
                group = subject = self.grid_groups[name]
                data.loc[data.image==name,"section"] = ""
            if not group or not subject:
                raise ValueError("Enter a group and subject for each image.")
            data.loc[data.image==name, ["group","subject"]] = [group,subject]
            self.picks.item(i,1).setText(group)
        data = data[data.image.isin(included)].copy()
        groups = list(dict.fromkeys(data.group))
        self.setup_groups(groups)
        if groups != [self.group_filter.itemText(i) for i in range(1,self.group_filter.count())]:
            old = self.group_filter.currentText()
            self.group_filter.clear()
            self.group_filter.addItem("All groups")
            self.group_filter.addItems(groups)
            if old in groups:
                self.group_filter.setCurrentIndex(groups.index(old)+1)
        limits,colors = {},[]
        source_names = list(self.base.ranges)
        active = self.active_channels()
        data = data[self.base.measurements.loc[data.index, "channel"].isin([source_names[j] for j in active])].copy()
        for j in active:
            old = source_names[j]
            name,lo,hi = [self.channels.item(j,k).text().strip() for k in range(3)]
            if name.casefold()=="merge":
                raise ValueError("Merge is reserved for the combined image. Rename this channel.")
            if not name or name.casefold() in {key.casefold() for key in limits}:
                raise ValueError("Give each channel a unique name, ignoring case.")
            lo,hi = float(lo),float(hi)
            if not isfinite(lo) or not isfinite(hi) or hi<=lo:
                raise ValueError(f"Check the low and high limits for {name}.")
            limits[name] = (lo,hi)
            mask = self.base.measurements.loc[data.index, 'channel']==old
            data.loc[mask,"channel"] = name
            data.loc[mask,"low"] = lo
            data.loc[mask,"high"] = hi
            colors.append(self.channels.cellWidget(j,3).property("rgb"))
        data["channel_index"] = data.channel.map({key:j+1 for j,key in enumerate(limits)})
        data["_source_order"] = data.image.map({name:i for i,name in enumerate(self.base.images)})
        data = data.sort_values(["_source_order","channel_index"]).drop(columns="_source_order")
        guidance = data if self.grid_groups else self.guide_values(data)
        for i, name in enumerate(self.base.images):
            values = guidance.loc[guidance.image==name,"brightest_mean"]
            if self.stat_source.currentIndex():
                values = values.iloc[:1]
            item = self.picks.item(i,2)
            item.setText(" / ".join(f"{v:.2f}" for v in values))
            item.setToolTip(item.text())
        self.picks.horizontalHeaderItem(2).setText(self.stat_column.currentText() if self.stat_source.currentIndex() else "Brightest 1%")
        mode = ("all","representative","manual")[self.mode.currentIndex()]
        self.proposals = []
        unguided = self.unguided and mode=="manual" and not self.stat_source.currentIndex()
        self.shortlists = {}
        rank_fields = self.flash_export and self.ranking.currentIndex()==1
        if not self.grid_groups and not unguided:
            if "guiding_value" in guidance:
                guidance = guidance.drop_duplicates("image").assign(channel=self.stat_column.currentText())
            self.shortlists = {}
            for group, rows in guidance.groupby("group",sort=False):
                if rank_fields:
                    ranked, _, _ = _rank_fields(rows)
                    self.proposals.append(ranked[0])
                    field = rows.drop_duplicates("image").set_index("image").loc[ranked[0]]
                    self.shortlists[group] = [f"{field.subject} {field.section}"]
                    continue
                ranked, _, _ = _rank_subjects(rows)
                self.shortlists[group] = ranked[:3]
                self.proposals.append(rows.loc[rows.subject==ranked[0],"image"].iloc[0])
        manual = mode=="manual"
        for i in range(self.picks.rowCount()):
            item = self.picks.item(i,0)
            flags = item.flags()
            item.setFlags(flags | Qt.ItemIsUserCheckable if manual else flags & ~Qt.ItemIsUserCheckable)
        if manual:
            chosen = [n for i,n in enumerate(self.base.images)
                      if self.picks.item(i,0).checkState()==Qt.Checked]
        else:
            chosen = list(included)
            if mode=="representative":
                mapping = data.set_index('image').group.to_dict()
                chosen = []
                for proposed in self.proposals:
                    key = mapping[proposed]
                    pick = self.overrides.get(key)
                    chosen.append(pick if mapping.get(pick)==key else proposed)
            for i,name in enumerate(self.base.images):
                self.picks.item(i,0).setCheckState(Qt.Checked if name in chosen else Qt.Unchecked)
        selected = [n for n in self.order if n in included and n in chosen]
        if not selected and validating is None and self.pages.currentIndex()>=3:
            raise ValueError("Choose at least one image.")
        data["selected"] = data.image.isin(selected)
        self.row_defaults = {rec.image:" ".join(str(v) for v in (rec.subject,rec.section) if str(v))
                             for rec in data.drop_duplicates("image").itertuples()}
        if [self.rows.item(i,0).text() for i in range(self.rows.rowCount())] != selected:
            self.rows.setRowCount(len(selected))
            for i,name in enumerate(selected):
                self.rows.setItem(i,0,cell(name,False))
                self.rows.setItem(i,1,cell(self.row_label(name)))
            self.rows.selectRow(0)
        else:
            for i,name in enumerate(selected):
                if self.rows.item(i,1).text()!=self.row_label(name):
                    self.rows.item(i,1).setText(self.row_label(name))
        enabled = self.show_bar.isChecked()
        self.pixel.setEnabled(enabled)
        self.length_menu.setEnabled(enabled)
        design = self.arrangement(data, selected)
        if self.allow_partial_bars:
            design["allow_partial_bars"] = True
        self.bar_error = None
        try:
            sizes = self.pixel_sizes(selected) if enabled else None
            scale_length = float(self.length.text()) if enabled else None
            if enabled and (not isfinite(scale_length) or scale_length<=0):
                raise ValueError("Set a positive scale bar length in Layout.")
        except ValueError as exc:
            if validating==4 or (validating is None and self.pages.currentIndex()>=3):
                raise
            self.bar_error = str(exc)
            sizes = scale_length = None
        options = dict(colors=colors,merge=self.merge.isChecked(),gap=self.gap.value(),
                       dpi=self.dpi.value(),panel_width=self.width_px.value(),
                       design=design, pixel_size_um=sizes, scale_bar_um=scale_length,
                       row_labels={n:self.captions[n] for n in selected})
        settings = dict(self.base.settings,channels=list(limits),ranges=limits,selection=mode)
        settings["quick_grid"] = bool(self.grid_groups)
        settings["unguided"] = unguided
        settings["rank_fields"] = rank_fields and not unguided and not self.grid_groups
        settings["embedded_measurement"] = self.stat_source.currentIndex()==2 and not self.grid_groups
        settings["orientations"] = {name:action for name,action in self.orientations.items() if name in included}
        settings["source_channels"] = [j+1 for j in active]
        settings["guiding_statistic"] = self.stat_column.currentText() if self.stat_source.currentIndex() and not self.grid_groups else "brightest_mean"
        if unguided:
            settings["guiding_statistic"] = "None"
        images = {n:a for n,a in self.view_planes.items() if n in included}
        return replace(self.base,images=images,measurements=data,selected=selected,ranges=limits,settings=settings),options

    def refresh(self):
        if self.job:
            self.pending = True
            return
        if self.base is None or self.load_failed:
            return
        self.updating = True
        try:
            if self.pages.currentIndex()==0:
                self.update_counts()
            if self.pages.currentIndex()==1 and self.inspected_channel(self.channels.currentRow())<0:
                self.sync_limits(-1)
                self.preview.scene().clear()
                self.preview.areas=()
                self.preview.panels=()
                self.preview.turns.hide()
                self.view_title.setText("No channels enabled")
                self.summary.clear()
                self.result=None
                self.error("Enable at least one channel.")
                return
            if self.result is None:
                result,options = self.snapshot()
            else:
                result,options = self.result, self.options
            page = self.pages.currentIndex()
            table = [self.meta, self.meta, self.picks, self.rows, self.rows][page]
            focus = table.item(max(0, table.currentRow()), 0).text()
            source_channel = self.inspected_channel(self.channels.currentRow())
            channel = self.channel_indexes.index(source_channel) if source_channel in self.channel_indexes else 0
            if page == 1:
                self.sync_limits(source_channel)
            group = self.group_filter.currentText() if self.group_filter.currentIndex()>0 else None
            if page == 2:
                self.start(partial(prepare,self.browser,result,options,self.target_group(),
                                   112 if self.dragging_limits() else 320),
                           partial(self.populate_choices,result,options),"Updating sections…",lock=False)
                return
            self.start(partial(self.browser.render, result, options, page, focus, channel, group,
                               draft=self.dragging_limits()),
                       partial(self.display, result, options, page, focus, channel),
                       "Updating preview…",lock=False)
        except Exception as e:
            self.error(e)
        finally:
            self.updating = False

    def display(self, result, options, page, focus, channel, rendered):
        image, areas = rendered
        self.preview.areas = areas
        self.preview.panels = self.browser.panels if page==3 else ()
        self.displayed_page = page
        self.view_title.setText([
            "Merged image" if len(result.ranges)>1 else "Source image",
            list(result.ranges)[channel] + " across images",
            "Compare and select", "Arrange rows", "Final figure"
        ][page])
        if page==3:
            self.layout_image = self.browser.layout_image
            self.preview.controls = self.layout_image.info.get("controls",{})
            for dialog in self.dialogs.values():
                if dialog.isVisible():
                    dialog.refresh(self.layout_image)
        self.draw(result, options, image)
        if getattr(self,"stopped_projection",False):
            self.stopped_projection = False
            self.status.setText("Projection stopped. The previous projection is still active.")
        if getattr(self,"projection_warning",None):
            self.error(self.projection_warning)
            self.projection_warning = None
        requested, self.export_request = self.export_request, None
        if requested and requested == self.destination.text().strip() and page == 4:
            self.export()

    def draw(self,result,options,image):
        self.result,self.options = result,options
        self.record_history()
        self.preview.show_image(image)
        count = len(result.selected)
        channels = len(result.ranges)
        panels = count*(channels+int(options["merge"] and channels>1))
        scale = image.info.get("preview_scale",1)
        detail = " · 2× preview" if scale==2 else ""
        self.summary.setText(f"{count} of {len(result.images)} images · {panels} panels · {image.width//scale} × {image.height//scale} px{detail}")
        page = self.pages.currentIndex()
        if page == 0:
            name = self.focus_image.currentText()
            _, h, w = self.base.images[name].shape
            self.summary.setText(f"{w} × {h} px   ·   {channels} channels   ·   {len(result.images)} images")
        elif page == 1:
            self.summary.setText("Click a field to inspect its merged image.")
        elif page == 2:
            self.summary.setText(f"{count} selected across all groups   ·   {panels} output panels")
        shortened = bool(image.info.get("shortened_labels"))
        if page==3 and shortened:
            self.summary.setText("Labels shortened to fit. Check External labels before export.   " + self.summary.text())
        self.label_warning.setVisible(page==4 and shortened)
        omitted = image.info.get("omitted_bars",{})
        details = [f"{name} — {reason}" for name,reason in omitted.items()]
        if page==3 and omitted:
            self.summary.setText(f"Scale bars omitted for {len(omitted)} of {count} images. See Calibration.")
        self.bar_warning.setVisible(page==4 and bool(omitted))
        self.bar_warning.setPlainText("\n".join(["Scale bars omitted"]+details) if details else "")
        self.file_summary()
        self.status.setStyleSheet("")
        if result.settings.get("colour_copies"):
            self.status.setText("Flattened RGB picture. Values measure display colours only. Use original images for fluorescence measurements.")
        elif result.settings.get("first_frame_only"):
            self.status.setText("Time series detected. Only the first time point is included.")
        elif page == 3:
            self.status.setText("Shift + drag to move labels or swap image rows. Drag to pan. Ctrl + wheel to zoom.")
        elif page == 4:
            self.status.setText("Export complete. Open folder to review the files." if self.open_output.isEnabled() and self.export_log.isVisible() else "Check the figure and choose where to save it.")
        else:
            self.status.setText("Ready" if self.source is not None else "Synthetic demo   ·   Open an image or folder to use your data.")

    def start(self,work,done,message,lock=True):
        self.relink_button.hide()
        self.pending_project = None
        self.status.setStyleSheet("")
        self.status.setText(message)
        self.pages.setEnabled(not lock)
        self.open_project_button.setEnabled(not lock)
        self.save_project_button.setEnabled(not lock)
        for step in self.steps:
            step.setEnabled(not lock)
        self.back.setEnabled(not lock and self.pages.currentIndex()>0)
        self.next.setEnabled(not lock)
        self.pending = False
        self.job = (self.pool.submit(work),done,lock)
        self.timer.start()

    def poll(self):
        future,done,locked = self.job
        if not future.done():
            return
        self.timer.stop()
        self.job = None
        self.pages.setEnabled(True)
        self.open_project_button.setEnabled(True)
        self.save_project_button.setEnabled(True)
        for step in self.steps:
            step.setEnabled(True)
        self.back.setEnabled(self.pages.currentIndex()>0)
        self.next.setEnabled(True)
        if self.load_stop is not None:
            stopped = self.load_stop.is_set()
            self.load_stop = None
            self.early_button.hide()
            self.cancel_button.setText("Close")
            self.cancel_button.setEnabled(True)
            if stopped and getattr(self,"projection_in_progress",False):
                self.projection_in_progress = False
                self.updating = True
                self.projection.setCurrentIndex(self.active_input[1])
                self.updating = False
                self.stopped_projection = True
                self.refresh()
                return
            if stopped:
                if self.early_dialog:
                    self.early_dialog.close()
                self.preview.scene().clear()
                self.view_title.clear()
                self.go(0)
                self.clear_inputs()
                self.reload_button.setText("Retry")
                self.status.setText("Loading stopped. Retry or choose another source.")
                return
        if getattr(self,"pending_projection",False) and not locked:
            self.pending_projection = False
            self.pending = False
            self.apply_projection()
            return
        projecting = getattr(self,"projection_in_progress",False)
        self.projection_in_progress = False
        if self.pending and not locked:
            self.pending = False
            self.refresh()
            return
        try:
            value = future.result()
            if locked or not self.debounce.isActive():
                done(value)
        except Exception as e:
            if projecting:
                self.updating = True
                self.projection.setCurrentIndex(self.active_input[1])
                self.updating = False
                self.projection_warning = f"Could not apply this projection. {e}"
                self.refresh()
                if not self.job:
                    self.error(self.projection_warning)
                    self.projection_warning = None
                return
            if self.cancelling:
                self.finish_export(e)
            if self.load_failed:
                if self.early_dialog:
                    self.early_dialog.close()
                self.preview.scene().clear()
                self.go(0)
                self.clear_inputs()
                self.reload_button.setText("Retry")
                self.error(f"Could not open images. {e} Choose Retry, Browse or Use demo.")
            else:
                self.error(e)

    def error(self,e):
        self.export_request = None
        self.status.setStyleSheet("color:#ac3130;")
        self.status.setText(str(e) or "Could not complete this step.")
        for dialog in self.dialogs.values():
            if dialog.isVisible():
                dialog.ok.setEnabled(False)
                dialog.message.setText(str(e))

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self,"Choose parent folder")
        if folder:
            self.destination.setText(folder)

    def saved(self,path):
        self.output_path = path.resolve()
        self.status.setText(f"Saved in {self.output_path}")
        self.finish_export()
        self.output_report(self.output_path)
        self.open_output.setEnabled(True)

    def open_folder_result(self):
        if not self.output_path or not self.output_path.is_dir():
            self.open_output.setEnabled(False)
            self.error(f"The figure folder was moved or is unavailable. Check {self.output_path}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output_path))):
            self.error(f"Could not open the folder. The figure is saved in {self.output_path}")
        else:
            self.status.setStyleSheet("")
            self.status.setText(f"Saved in {self.output_path}")

    def save_table(self):
        if self.result is None or self.job:
            self.error("Wait for a valid preview before saving measurements.")
            return
        path = QFileDialog.getSaveFileName(self,"Save measurements","measurements.csv","CSV (*.csv)")[0]
        if path:
            try:
                self.result.to_csv(path)
                self.status.setText(f"Saved {path}")
            except Exception as e:
                self.error(e)

    def confirm_close(self):
        if self.base is None or (self.source is None and not self.project_name):
            return True
        answer = QMessageBox.question(self,"Close FigurePanelBuilder?",
            "Close this window? Any changes since the last project save will be lost.",
            QMessageBox.Close | QMessageBox.Cancel,QMessageBox.Cancel)
        return answer==QMessageBox.Close

    def request_close(self):
        if self.load_stop is not None:
            self.load_stop.set()
            self.cancel_button.setEnabled(False)
            self.status.setText("Stopping after the current image…")
            return
        if self.job and self.job[2]:
            self.error("Allow the current operation to finish before closing.")
        elif self.confirm_close():
            self.close()

    def closeEvent(self,event):
        if self.job and self.job[2]:
            self.error("Allow the current operation to finish before closing.")
            event.ignore()
            return
        if event.spontaneous() and not self.confirm_close():
            event.ignore()
            return
        self.debounce.stop()
        self.timer.stop()
        self.idle.stop()
        self.discard_draft()
        self.pool.shutdown(wait=False,cancel_futures=True)
        _windows.discard(self)
        super().closeEvent(event)


_windows = set()


def launch(source=None):
    app = QApplication.instance()
    standalone = app is None
    if standalone:
        app = QApplication(["FigurePanelBuilder"])
        app.setStyle("Fusion")
    window = Window(source,first_page=standalone)
    show_window(window)
    if standalone:
        app.exec()
    return window


def window_position(screen,frame,previous=None):
    """Keep the whole frame on the chosen screen, including negative monitor origins."""
    def position(start,extent,size,old):
        last = start+max(0,extent-size)
        if old is None:
            return (start+last)//2
        offset = 36 if last-old>=old-start else -36
        # Allow for the frame margin that some platforms add on move.
        inset = min(6,(last-start)//2)
        return max(start+inset,min(last-inset,old+offset))
    return (position(screen.x(),screen.width(),frame.width(),previous.x() if previous else None),
            position(screen.y(),screen.height(),frame.height(),previous.y() if previous else None))


def show_window(window,previous=None):
    screen = window.screen().availableGeometry()
    window.resize(min(window.width(),screen.width()-40),min(window.height(),screen.height()-75))
    titles = {editor.windowTitle() for editor in _windows}
    title = window.windowTitle()
    number = 1
    while window.windowTitle() in titles:
        number += 1
        window.setWindowTitle(f"{title} ({number})")
    _windows.add(window)
    window.show()
    window.move(*window_position(screen,window.frameGeometry(),
                                 previous.frameGeometry() if previous is not None else None))
