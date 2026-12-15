"""Qt desktop workflow. All measurements and exports use the public pipeline."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from functools import partial
from math import isfinite

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout, QFormLayout,
    QHeaderView, QLabel, QStackedWidget, QLineEdit, QComboBox, QSpinBox,
    QTableWidget, QTableWidgetItem, QCheckBox, QFileDialog, QColorDialog,
    QGraphicsView, QGraphicsScene, QSplitter, QAbstractItemView, QScrollArea,
)
from . import analyze, demo, _select, _metadata
from .layout import PALETTE

STEPS = ("Images", "Channels", "Choose images", "Layout", "Export")
STYLE = """
QWidget { font-size: 14px; color: #183047; }
#window, QStackedWidget, QScrollArea { background: #f5f7fa; }
QLabel#brand { font-size: 20px; font-weight: 700; }
QLabel#heading { font-size: 18px; font-weight: 600; }
QLabel#muted { color: #50647b; }
QPushButton, QComboBox, QSpinBox, QLineEdit {
  padding: 6px 9px; border: 1px solid #c7d2df; border-radius: 5px;
  background: white; min-height: 19px; }
QPushButton:hover { background: #e6edf6; }
QPushButton:checked { border: 1px solid #166b77; background: #d9efed;
  color: #105e63; font-weight: 600; }
QPushButton#primary { background: #106b70; color: white; border-color: #106b70; }
QPushButton#primary:hover { background: #075359; }
QPushButton:disabled { color: #8795a6; background: #e9edf2; border-color: #e0e6ec; }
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
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.factor = 0

    def show_image(self, image):
        data = image.tobytes()
        qt = QImage(data, image.width, image.height, image.width*3, QImage.Format_RGB888)
        self.scene().clear()
        panel = self.scene().addPixmap(QPixmap.fromImage(qt.copy()))
        panel.setTransformationMode(Qt.SmoothTransformation)
        self.setSceneRect(panel.boundingRect())
        self.zoom()

    def zoom(self, index=None):
        if index is not None:
            self.factor = (0, .5, 1, 2)[index]
        self.resetTransform()
        if self.factor:
            self.scale(self.factor, self.factor)
        elif not self.sceneRect().isEmpty():
            self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "factor"):
            self.zoom()


class Window(QWidget):
    def __init__(self, source=None):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("FigurePanelBuilder")
        self.setStyleSheet(STYLE)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.resize(1240, 790)
        self.setMinimumSize(870, 570)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="panels")
        self.job = self.base = self.result = self.source = None
        self.updating = False
        self.load_failed = False
        self.pending = False
        self.output_path = None
        self.timer = QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self.poll)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.refresh)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("FigurePanelBuilder", "brand"))
        top.addStretch()
        self.source_label = label("")
        top.addWidget(self.source_label)
        top.addWidget(button("Python guide", lambda: QDesktopServices.openUrl(
            QUrl("https://github.com/Jay2owe/FigurePanelBuilder/blob/main/docs/Desktop.md"))))
        outer.addLayout(top)
        self.steps = [button(f"{i+1}   {s}", partial(self.go, i)) for i,s in enumerate(STEPS)]
        nav = QHBoxLayout()
        for step in self.steps:
            step.setCheckable(True)
            nav.addWidget(step, 1)
        outer.addLayout(nav)
        split = QSplitter()
        split.setHandleWidth(15)
        outer.addWidget(split, 1)
        left = QWidget()
        view = QVBoxLayout(left)
        view.setContentsMargins(0,0,0,0)
        self.preview = Preview()
        view.addWidget(self.preview, 1)
        self.summary = label("")
        zoom = combo(["Fit", "50%", "100%", "200%"])
        zoom.currentIndexChanged.connect(self.preview.zoom)
        bar = QHBoxLayout()
        bar.addWidget(self.summary, 1)
        bar.addWidget(QLabel("Zoom"))
        bar.addWidget(zoom)
        view.addLayout(bar)
        split.addWidget(left)
        self.pages = QStackedWidget()
        self.pages.setMinimumWidth(395)
        split.addWidget(self.pages)
        split.setSizes([785,415])
        split.setChildrenCollapsible(False)
        self.status = label("")
        self.back = button("Back", lambda: self.go(self.pages.currentIndex()-1))
        self.next = button("", self.forward, True)
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(self.back)
        footer.addWidget(self.next)
        outer.addLayout(footer)
        self.build_pages()
        self.go(0)
        self.load(source)

    def page(self, title, hint):
        wrapper = QScrollArea()
        wrapper.setWidgetResizable(True)
        wrapper.setFrameShape(QScrollArea.NoFrame)
        page = QWidget()
        page.setObjectName("window")
        box = QVBoxLayout(page)
        box.setContentsMargins(3,4,6,4)
        box.setSpacing(11)
        box.addWidget(label(title, "heading"))
        box.addWidget(label(hint))
        wrapper.setWidget(page)
        self.pages.addWidget(wrapper)
        return box

    def build_pages(self):
        box = self.page("Images and metadata", "Open a TIFF or a folder of TIFFs. Double-click a group or subject to edit it.")
        box.addLayout(row(button("Open TIFF", self.open_file), button("Open folder", self.open_folder),
                          button("Use demo", lambda: self.load(None))))
        self.axes = combo(["Auto","YX","CYX","ZYX","ZCYX","CZYX","YXC"])
        self.projection = combo(["Maximum","Mean","Sum"])
        box.addLayout(row(QLabel("Axes"), self.axes, QLabel("Depth"), self.projection))
        box.addWidget(button("Reload with these settings", self.reload))
        self.meta = table("Image", "Group", "Subject")
        box.addWidget(self.meta, 1)
        box.addWidget(button("Import metadata CSV", self.import_metadata))
        self.meta.itemChanged.connect(self.changed)
        self.axes.currentIndexChanged.connect(self.source_changed)
        self.projection.currentIndexChanged.connect(self.source_changed)

        box = self.page("Shared contrast", "Edit names and limits in the table. Each range applies to every image. Click a colour to change it.")
        self.channels = table("Channel","Low","High","Colour")
        self.channels.itemChanged.connect(self.changed)
        box.addWidget(self.channels, 1)
        box.addWidget(button("Reset to cohort ranges", self.reset_limits))
        self.merge = QCheckBox("Include merged column")
        self.merge.setChecked(True)
        self.merge.toggled.connect(self.changed)
        box.addWidget(self.merge)

        box = self.page("Choose images", "Representative selects one section per group using subject averages. Choose Manual to tick individual rows.")
        self.mode = combo(["All images", "Representative", "Manual"])
        self.mode.currentIndexChanged.connect(self.changed)
        box.addWidget(self.mode)
        self.picks = table("Image","Group","Brightest 1%")
        self.picks.itemChanged.connect(self.changed)
        box.addWidget(self.picks, 1)
        box.addWidget(label("Values show the mean of the brightest 1% of pixels in channel order, before contrast adjustment."))

        box = self.page("Layout and labels", "Double-click a row label to annotate the figure. Select a row to change its position.")
        self.rows = table("Source","Row label")
        self.rows.itemChanged.connect(self.changed)
        box.addWidget(self.rows,1)
        box.addLayout(row(button("Move up", lambda:self.move_row(-1)),
                          button("Move down", lambda:self.move_row(1))))
        form = QFormLayout()
        self.width_px = self.number(96,4096,320)
        self.gap = self.number(0,160,8)
        form.addRow("Panel width (px)", self.width_px)
        form.addRow("Gap (px)", self.gap)
        self.show_bar = QCheckBox("Draw scale bars")
        self.show_bar.toggled.connect(self.changed)
        form.addRow(self.show_bar)
        self.pixel = QLineEdit()
        self.length = QLineEdit("10")
        for field in (self.pixel,self.length):
            field.textChanged.connect(self.changed)
        form.addRow("Pixel size (µm/px)", self.pixel)
        form.addRow("Bar length (µm)", self.length)
        box.addLayout(form)

        box = self.page("Export figure", "Choose a new folder. Existing files and folders are never replaced.")
        self.destination = QLineEdit()
        self.destination.setPlaceholderText("New output folder")
        box.addLayout(row(self.destination, button("Browse",self.browse)))
        self.dpi = self.number(36,2400,300)
        box.addLayout(row(QLabel("Print resolution (dpi)"),self.dpi))
        self.files = label("")
        box.addWidget(self.files)
        box.addWidget(label("The figure includes labels and scale bars. Individual TIFFs contain display-scaled RGB pixels at the original dimensions."))
        box.addWidget(button("Save measurements only…",self.save_table))
        self.open_output = button("Open exported folder",self.open_folder_result)
        self.open_output.hide()
        box.addWidget(self.open_output)
        box.addStretch()

    def number(self, low, high, value):
        spin = QSpinBox()
        spin.setRange(low,high)
        spin.setValue(value)
        spin.valueChanged.connect(self.changed)
        return spin

    def go(self, index):
        index = min(4,max(0,index))
        self.pages.setCurrentIndex(index)
        for i,step in enumerate(self.steps):
            step.setChecked(index == i)
        self.back.setEnabled(index > 0)
        self.next.setText("Export figure" if index == 4 else "Next · " + STEPS[index+1])

    def forward(self):
        if self.pages.currentIndex() == 4:
            self.export()
        else:
            self.go(self.pages.currentIndex()+1)

    def open_file(self):
        name = QFileDialog.getOpenFileName(self,"Open TIFF", "", "TIFF (*.tif *.tiff *.TIF *.TIFF)")[0]
        if name:
            self.load(Path(name))

    def open_folder(self):
        name = QFileDialog.getExistingDirectory(self,"Open a folder of TIFFs")
        if name:
            self.load(Path(name))

    def source_changed(self):
        if not self.updating:
            self.status.setText("Reload to apply the new axes or depth projection.")
            self.result = None
            self.debounce.stop()
            self.pending = True if self.job else False

    def reload(self):
        self.load(self.source, reload=True)

    def load(self, source, reload=False):
        if self.job:
            self.status.setText("Wait for the current preview to finish.")
            return
        if not reload and source is None:
            self.updating = True
            self.axes.setCurrentIndex(0)
            self.updating = False
        example = source is None
        axes = self.axes.currentText()
        projection = ("max","mean","sum")[self.projection.currentIndex()]
        def read():
            return analyze(demo() if example else source,
                           axes=None if example or axes == "Auto" else axes,
                           channels=["Nuclei","Signal"] if example else None,
                           projection=projection)
        self.debounce.stop()
        self.result = None
        self.source = source
        self.load_failed = True
        self.start(read, partial(self.loaded,source,reload), "Reading images…")

    def loaded(self, source, reload, result):
        self.updating = True
        previous = {self.meta.item(i,0).text(): [self.meta.item(i,j).text() for j in (1,2)]
                    for i in range(self.meta.rowCount())} if reload else {}
        self.rows.setRowCount(0)
        self.source = source
        self.base = result
        self.load_failed = False
        self.result = None
        self.active_input = (self.axes.currentText(), self.projection.currentIndex())
        example = source is None
        self.source_label.setText("Synthetic demo" if example else
            ("Array collection" if isinstance(source,dict) else Path(source).name))
        self.source_label.setToolTip(str(source) if source is not None else "Six synthetic images")
        names = list(result.images)
        self.order = names.copy()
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
        self.channels.setRowCount(len(result.ranges))
        for j,name in enumerate(result.ranges):
            self.channels.setItem(j,0,cell(name))
            self.color(j, "white" if len(result.ranges)==1 else PALETTE[j%len(PALETTE)])
        self.reset_limits()
        self.mode.setCurrentIndex(1 if example else 0)
        self.merge.setChecked(True)
        self.merge.setEnabled(len(result.ranges)>1)
        self.pixel.setText("0.5" if example else "")
        self.show_bar.setChecked(example)
        self.destination.clear()
        self.open_output.hide()
        self.updating = False
        self.refresh()

    def color(self,j,value):
        swatch = button("",partial(self.pick_color,j))
        swatch.setProperty("rgb",value)
        swatch.setToolTip(value)
        swatch.setAccessibleName("Change channel colour")
        swatch.setStyleSheet(f"background:{value}; margin:4px 9px; padding:0; min-height:12px;")
        self.channels.setCellWidget(j,3,swatch)

    def pick_color(self,j):
        from PySide6.QtGui import QColor
        c = QColorDialog.getColor(QColor(self.channels.cellWidget(j,3).property("rgb")),self)
        if c.isValid():
            self.color(j,c.name())
            self.changed()

    def reset_limits(self):
        if self.base is None:
            return
        for i,(lo,hi) in enumerate(self.base.ranges.values()):
            self.channels.setItem(i,1,cell(f"{lo:.12g}"))
            self.channels.setItem(i,2,cell(f"{hi:.12g}"))

    def import_metadata(self):
        path = QFileDialog.getOpenFileName(self,"Load metadata", "", "CSV (*.csv)")[0]
        if path:
            try:
                metadata = _metadata(list(self.base.images),path)
                for i,v in enumerate(metadata.itertuples()):
                    self.meta.item(i,1).setText(v.group)
                    self.meta.item(i,2).setText(v.subject)
            except Exception as e:
                self.error(e)

    def move_row(self,delta):
        i = self.rows.currentRow()
        j = i+delta
        if i<0 or not 0<=j<self.rows.rowCount():
            return
        a,b = (self.order.index(self.rows.item(k,0).text()) for k in (i,j))
        self.order[a],self.order[b] = self.order[b],self.order[a]
        self.updating = True
        for col in range(2):
            first = self.rows.takeItem(i,col)
            self.rows.setItem(i,col,self.rows.takeItem(j,col))
            self.rows.setItem(j,col,first)
        self.rows.selectRow(j)
        self.updating = False
        self.changed()

    def changed(self,*_):
        if not self.updating:
            self.result = None
            self.debounce.start(170)

    def snapshot(self):
        if self.active_input != (self.axes.currentText(),self.projection.currentIndex()):
            raise ValueError("Reload the images to apply the axes or depth change.")
        data = self.base.measurements.copy()
        for i,name in enumerate(self.base.images):
            group,subject = [self.meta.item(i,j).text().strip() for j in (1,2)]
            if not group or not subject:
                raise ValueError("Enter a group and subject for each image.")
            data.loc[data.image==name, ["group","subject"]] = [group,subject]
            self.picks.item(i,1).setText(group)
        limits,colors = {},[]
        for j,old in enumerate(self.base.ranges):
            name,lo,hi = [self.channels.item(j,k).text().strip() for k in range(3)]
            if not name or name in limits:
                raise ValueError("Give each channel a unique name.")
            lo,hi = float(lo),float(hi)
            if not isfinite(lo) or not isfinite(hi) or hi<=lo:
                raise ValueError(f"Check the low and high limits for {name}.")
            limits[name] = (lo,hi)
            mask = self.base.measurements.channel==old
            data.loc[mask,"channel"] = name
            data.loc[mask,"low"] = lo
            data.loc[mask,"high"] = hi
            colors.append(self.channels.cellWidget(j,3).property("rgb"))
        mode = ("all","representative","manual")[self.mode.currentIndex()]
        manual = mode=="manual"
        self.picks.setEnabled(manual)
        if manual:
            chosen = [n for i,n in enumerate(self.base.images)
                      if self.picks.item(i,0).checkState()==Qt.Checked]
        else:
            chosen = _select(data,mode)
            for i,name in enumerate(self.base.images):
                self.picks.item(i,0).setCheckState(Qt.Checked if name in chosen else Qt.Unchecked)
        selected = [n for n in self.order if n in chosen]
        if not selected:
            raise ValueError("Choose at least one image.")
        data["selected"] = data.image.isin(selected)
        for i in range(self.rows.rowCount()):
            key = self.rows.item(i,0).text()
            self.captions[key] = self.rows.item(i,1).text()
        if [self.rows.item(i,0).text() for i in range(self.rows.rowCount())] != selected:
            self.rows.setRowCount(len(selected))
            for i,name in enumerate(selected):
                self.rows.setItem(i,0,cell(name,False))
                self.rows.setItem(i,1,cell(self.captions[name]))
            self.rows.selectRow(0)
        enabled = self.show_bar.isChecked()
        self.pixel.setEnabled(enabled)
        self.length.setEnabled(enabled)
        if enabled and not self.pixel.text().strip():
            raise ValueError("Enter the horizontal pixel size in Layout before using a scale bar.")
        options = dict(colors=colors,merge=self.merge.isChecked(),gap=self.gap.value(),
                       dpi=self.dpi.value(),panel_width=self.width_px.value(),
                       pixel_size_um=float(self.pixel.text()) if enabled else None,
                       scale_bar_um=float(self.length.text()) if enabled else None,
                       row_labels={n:self.captions[n] for n in selected})
        settings = dict(self.base.settings,channels=list(limits),ranges=limits,selection=mode)
        return replace(self.base,measurements=data,selected=selected,ranges=limits,settings=settings),options

    def refresh(self):
        if self.job:
            self.pending = True
            return
        if self.base is None or self.load_failed:
            return
        self.updating = True
        try:
            result,options = self.snapshot()
            self.start(partial(result.render,**options),partial(self.draw,result,options),
                       "Updating preview…",lock=False)
        except Exception as e:
            self.error(e)
        finally:
            self.updating = False

    def draw(self,result,options,image):
        self.result,self.options = result,options
        self.preview.show_image(image)
        count = len(result.selected)
        channels = len(result.ranges)
        panels = count*(channels+int(options["merge"] and channels>1))
        self.summary.setText(f"{count} of {len(result.images)} images   ·   {panels} panels   ·   {image.width} × {image.height} px")
        self.files.setText(f"figure.png  •  figure.svg\n{panels} individual TIFF panels\nmeasurements.csv  •  manifest.csv\nsettings.json")
        self.status.setStyleSheet("")
        self.status.setText("Ready" if self.source is not None else "Synthetic demo   ·   Open a TIFF or folder to use your images.")

    def start(self,work,done,message,lock=True):
        self.status.setStyleSheet("")
        self.status.setText(message)
        self.pages.setEnabled(not lock)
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
        for step in self.steps:
            step.setEnabled(True)
        self.back.setEnabled(self.pages.currentIndex()>0)
        self.next.setEnabled(True)
        if self.pending and not locked:
            self.pending = False
            self.refresh()
            return
        try:
            value = future.result()
            if locked or not self.debounce.isActive():
                done(value)
        except Exception as e:
            if self.load_failed:
                self.preview.scene().clear()
                self.summary.clear()
                self.source_label.setText("No image loaded")
                self.go(0)
                self.error(f"Could not open images. {e} Choose another file or Use demo.")
            else:
                self.error(e)

    def error(self,e):
        self.status.setStyleSheet("color:#ac3130;")
        self.status.setText(str(e) or "Could not complete this step.")

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self,"Choose parent folder")
        if folder:
            self.destination.setText(str(Path(folder)/"Figure Panels"))

    def export(self):
        path = self.destination.text().strip()
        if not path:
            self.error("Choose a new folder for your figure.")
        elif self.job or self.result is None:
            self.error("Wait for a valid preview before exporting.")
        else:
            self.start(partial(self.result.export,Path(path).expanduser(),**self.options),
                       self.saved,"Writing panels and tables…")

    def saved(self,path):
        self.output_path = path.resolve()
        self.status.setText(f"Saved in {self.output_path}")
        self.open_output.show()

    def open_folder_result(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output_path)))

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

    def closeEvent(self,event):
        if self.job and self.job[2]:
            self.error("Allow the current operation to finish before closing.")
            event.ignore()
            return
        self.debounce.stop()
        self.timer.stop()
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
    window = Window(source)
    screen = window.screen().availableGeometry()
    window.resize(min(window.width(),screen.width()-40),min(window.height(),screen.height()-75))
    _windows.add(window)
    window.show()
    if standalone:
        app.exec()
    return window
