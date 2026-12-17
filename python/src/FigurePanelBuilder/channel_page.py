"""Channel setup and guiding statistic for the wizard."""
import csv
from functools import partial
import math
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from .preview import Browser

COLOURS = {"Blue": "#0000ff", "Magenta": "#ff00ff", "Green": "#00ff00",
           "Cyan": "#00ffff", "Yellow": "#ffff00", "Grey": "#ffffff", "Red": "#ff0000"}


def read_statistic(path, column, images):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        file_key = next((k for k in ("File","Filename","image") if k in fields), None)
        if not file_key or column not in fields or column == file_key:
            raise ValueError("Choose a numeric column and include File or Filename in the CSV.")
        values = {}
        for row in reader:
            key = (row[file_key] or "").strip()
            if key in values:
                raise ValueError(f"Repeated file in statistic CSV: {key}")
            try:
                v = float(row[column])
                if not math.isfinite(v):
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValueError(f"Expected a finite number for {key} in {column}.") from None
            values[key] = v
        missing = set(images) - set(values)
        if missing:
            raise ValueError(f"Missing statistic for {sorted(missing)[0]}.")
        return values


class ChannelPage:
    def build_channels(self):
        from .desktop import button, combo, label, row, table
        box = self.page("", "")
        self.detected = label("")
        box.addWidget(self.detected)
        self.channels = table("Name","Low","High","Tint","Use","Colour","Order")
        self.channels.itemChanged.connect(self.changed)
        header = self.channels.horizontalHeader()
        for index, logical in enumerate((4,0,5,3,6,1,2)):
            header.moveSection(header.visualIndex(logical), index)
        for col, width in ((3,65),(4,86),(5,116),(6,100)):
            header.setSectionResizeMode(col,W.QHeaderView.Fixed)
            self.channels.setColumnWidth(col,width)
        self.channels.verticalHeader().setDefaultSectionSize(52)
        box.addWidget(self.channels, 1)
        self.contrast_title = label("")
        self.sliders = []
        self.range_controls = W.QWidget()
        contrast = W.QVBoxLayout(self.range_controls)
        contrast.setContentsMargins(0,0,0,0)
        contrast.addWidget(self.contrast_title)
        for col, text in enumerate(("Low","High"),1):
            slider = W.QSlider(Qt.Horizontal)
            slider.setRange(0,1000)
            slider.setAccessibleName(text+" display limit")
            slider.valueChanged.connect(partial(self.adjust_limit,col))
            self.sliders.append(slider)
            contrast.addLayout(row(W.QLabel(text),slider))
        contrast.addWidget(button("Reset to cohort ranges",self.reset_limits))
        box.addWidget(self.range_controls)
        self.merge = W.QCheckBox("Include merged column")
        self.merge.setChecked(True)
        self.merge.toggled.connect(self.changed)
        self.projection.addItems(["Maximum projection","Mean","Sum","First slice"])
        self.projection.currentIndexChanged.connect(self.source_changed)
        self.projection.activated.connect(self.apply_projection)
        depth = row(W.QLabel("Z handling"), self.projection, self.merge)
        depth.addStretch()
        box.addLayout(depth)
        self.in_measurement = False
        self.figure_name = ""
        self.unguided = False
        self.stat_source = combo(["Built-in brightest 1%", "Numeric CSV column"])
        self.stat_file = W.QLineEdit()
        self.stat_file.setPlaceholderText("File or Filename column required")
        self.stat_column = combo([])
        self.stat_column.setEditable(True)
        self.stat_load = button("Browse…",self.pick_stat)
        self.stat_source.currentIndexChanged.connect(self.stat_changed)
        self.stat_column.currentTextChanged.connect(self.changed)
        self.stat_file.textChanged.connect(self.changed)
        box.addLayout(row(W.QLabel("Guiding statistic"),self.stat_source,self.stat_file,
                          self.stat_load,W.QLabel("Column"),self.stat_column))
        quick = row(button("Quick grid",self.quick_grid),label("Use every included image in one grid."))
        quick.addStretch()
        box.addLayout(quick)

    def set_measurement(self, column, values):
        """Attach one finite PyFLASH measurement per original image."""
        if not isinstance(column,str) or not column.strip() or set(values)!=set(self.base.images):
            raise ValueError("Match the measurement to every original image.")
        values = {k:float(v) for k,v in values.items()}
        if not all(math.isfinite(v) for v in values.values()):
            raise ValueError("Use a finite measurement for every image.")
        self.unguided = False
        self.measurement = dict(column=column,values=values)
        if self.stat_source.count()==2:
            self.stat_source.addItem("PyFLASH measurement")
        self.stat_source.setCurrentIndex(2)
        self.stat_changed()

    def stat_changed(self, *_):
        inline = self.stat_source.currentIndex()==2
        for field in (self.stat_file,self.stat_load):
            field.setVisible(not inline)
            field.setEnabled(self.stat_source.currentIndex()==1)
        self.stat_column.setEnabled(self.stat_source.currentIndex()==1)
        if inline:
            if not self.in_measurement:
                self.csv_column = self.stat_column.currentText()
            self.stat_column.setCurrentText(self.measurement["column"])
        elif self.in_measurement:
            self.stat_column.setCurrentText(self.csv_column)
        self.in_measurement = inline
        self.changed()

    def pick_stat(self):
        path = W.QFileDialog.getOpenFileName(self,"Choose statistics","","CSV (*.csv)")[0]
        if not path:
            return
        try:
            with Path(path).open(encoding="utf-8-sig",newline="") as f:
                fields = next(csv.reader(f),[])
            self.stat_column.clear()
            self.stat_column.addItems([s for s in fields if s not in ("Filename","File","image")])
            self.stat_file.setText(path)
        except (OSError, csv.Error, UnicodeError) as e:
            self.error(e)

    def init_channels(self, saved=None):
        from .desktop import cell, button, combo
        names = list(self.base.ranges)
        # Qt defers deletion of replaced cell widgets until the next event loop.
        for i in range(self.channels.rowCount()):
            for col in (3,5,6):
                old = self.channels.cellWidget(i,col)
                if old is not None:
                    old.hide()
        self.channels.setRowCount(0)
        self.channels.setRowCount(len(names))
        self.detected.setText(f"Detected {len(names)} channel{'s' if len(names)!=1 else ''} in the first image")
        self.stat_source.setCurrentIndex(0)
        self.figure_name = ""
        self.unguided = False
        self.measurement = None
        if self.stat_source.count()>2:
            self.stat_source.removeItem(2)
        self.stat_changed()
        self.stat_file.clear()
        self.stat_column.clear()
        self.channel_indexes = list(range(len(names)))
        self.view_planes = self.base.images
        detected = self.base.settings.get("imagej_palettes",{}).get(next(iter(self.base.images)),[])
        if len(detected)!=len(names):
            detected = [None]*len(names)
        copies = self.base.settings.get("colour_copies",False)
        if copies:
            detected = ["#ff0000","#00ff00","#0000ff"]
            self.detected.setText("Flattened RGB picture. Red, green and blue intensities cannot recover the original channels.")
        elif any(detected):
            self.detected.setText(self.detected.text()+" · Colours from ImageJ")
        for j, name in enumerate(names):
            title = name if self.source is None else f"C{j+1}"
            self.channels.setItem(j,0,cell(("Red","Green","Blue")[j] if copies else title))
            enabled = cell(f"C{j+1}",False)
            enabled.setCheckState(Qt.Checked)
            self.channels.setItem(j,4,enabled)
            palette = combo([*COLOURS,"Custom"])
            self.channels.setCellWidget(j,5,palette)
            palette.currentTextChanged.connect(partial(self.choose_colour, j))
            self.color(j, detected[j] or list(COLOURS.values())[j%len(COLOURS)])
            holder = W.QWidget()
            buttons = W.QHBoxLayout(holder)
            buttons.setContentsMargins(1,2,1,2)
            for delta, char, side in ((-1,"▲","left"),(1,"▼","right")):
                b = button(char, partial(self.move_channel,j,delta))
                b.setToolTip(f"Move C{j+1} one panel to the {side}")
                b.setAccessibleName(b.toolTip())
                buttons.addWidget(b)
            self.channels.setCellWidget(j,6,holder)
        self.reset_limits()
        self.update_arrows()

    def update_arrows(self):
        h = self.channels.verticalHeader()
        for j in range(self.channels.rowCount()):
            buttons = self.channels.cellWidget(j,6).layout()
            buttons.itemAt(0).widget().setEnabled(h.visualIndex(j)>0)
            buttons.itemAt(1).widget().setEnabled(h.visualIndex(j)<h.count()-1)

    def move_channel(self, j, delta):
        header = self.channels.verticalHeader()
        before = header.visualIndex(j)
        if 0 <= before+delta < header.count():
            header.moveSection(before,before+delta)
            self.update_arrows()
            self.channels.setCurrentCell(j,0)
            self.changed()

    def choose_colour(self, j, text):
        if text in COLOURS:
            self.color(j, COLOURS[text])
            self.channels.setCurrentCell(j,0)
            self.changed()
        elif text == "Custom":
            self.pick_color(j)
            self.sync_palette(j,self.channels.cellWidget(j,3).property("rgb"))

    def sync_palette(self, j, colour):
        palette = self.channels.cellWidget(j,5)
        palette.blockSignals(True)
        palette.setCurrentText(next((k for k,v in COLOURS.items() if v==QColor(colour).name()),"Custom"))
        palette.blockSignals(False)

    def active_channels(self):
        h = self.channels.verticalHeader()
        indexes = [h.logicalIndex(i) for i in range(h.count())]
        active = [j for j in indexes if self.channels.item(j,4).checkState()==Qt.Checked]
        if not active:
            raise ValueError("Enable at least one channel.")
        key = (tuple(active), tuple(sorted(self.orientations.items())))
        if key != self.channel_key:
            from .chooser import TRANSFORMS
            self.channel_key = key
            self.idle.stop()
            self.channel_indexes = active
            self.view_planes = (self.base.images if active==list(range(h.count())) else
                                {n: planes[active] for n,planes in self.base.images.items()})
            self.view_planes = {name:TRANSFORMS[self.orientations.get(name,'normal')](plane)
                                for name,plane in self.view_planes.items()}
            self.browser = Browser(self.view_planes)
        return active

    def guide_values(self, data):
        if not self.stat_source.currentIndex():
            return data
        if self.stat_source.currentIndex()==2:
            data["guiding_value"] = data.image.map(self.measurement["values"])
            return data.assign(brightest_mean=data.guiding_value)
        path = self.stat_file.text().strip()
        column = self.stat_column.currentText().strip()
        if not path or not column:
            raise ValueError("Choose your statistic CSV and numeric column in Channels.")
        values = read_statistic(path, column, data.image.unique())
        data["guiding_value"] = data.image.map(values)
        return data.assign(brightest_mean=data.guiding_value)
