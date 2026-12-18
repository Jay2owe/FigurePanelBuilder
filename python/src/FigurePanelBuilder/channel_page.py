"""Channel setup and guiding statistic for the wizard."""
import csv
from functools import partial
import math
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from .preview import Browser
from .metadata_csv import name_lookup, restore

COLOURS = {"Blue": "#0000ff", "Magenta": "#ff00ff", "Green": "#00ff00",
           "Cyan": "#00ffff", "Yellow": "#ffff00", "Grey": "#ffffff", "Red": "#ff0000"}


def read_statistic(path, column, images, *, sources=None):
    required = set(images)
    lookup = name_lookup(required if sources is None else sources)
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = [s.strip() for s in reader.fieldnames or []]
        if len(set(fields))!=len(fields):
            raise ValueError("Use unique column names in the statistic CSV.")
        reader.fieldnames = fields
        file_key = next((k for k in ("File","Filename","image") if k in fields), None)
        if not file_key or column not in fields or column == file_key:
            raise ValueError("Choose a numeric column and include File or Filename in the CSV.")
        values = {}
        for row in reader:
            raw = restore((row[file_key] or "").strip(),(row.get("FPBMetadataVersion") or "").strip())
            key = lookup.get(raw.replace("\\","/"))
            if key is None:
                raise ValueError(f"Unknown or ambiguous statistic file: {raw}. Include its subfolder and extension.")
            if key not in required:
                continue
            if key in values:
                raise ValueError(f"Repeated file in statistic CSV: {key}")
            try:
                v = float(row[column])
                if not math.isfinite(v):
                    raise ValueError()
            except (ValueError, TypeError):
                raise ValueError(f"Expected a finite number for {key} in {column}.") from None
            values[key] = v
        missing = required - set(values)
        if missing:
            raise ValueError(f"Missing statistic for {sorted(missing)[0]}.")
        return values


class ChannelName(W.QLineEdit):
    def __init__(self,table,row,name):
        super().__init__(name)
        self.table=table
        self.row=row

    def focusInEvent(self,event):
        self.table.setCurrentCell(self.row,0)
        super().focusInEvent(event)


class ChannelSwitch(W.QCheckBox):
    """A whole-row click target for the source switch, including its C number."""

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter, QPen
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        top=(self.height()-24)//2
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#33954b" if self.isChecked() else "#75849a"))
        painter.drawRoundedRect(6,top,46,24,12,12)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(30 if self.isChecked() else 8,top+2,20,20)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(self.rect().adjusted(59,0,0,0),Qt.AlignVCenter|Qt.AlignLeft,self.text())
        if self.hasFocus():
            painter.setPen(QPen(QColor("#007681"),1,Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(3,top-3,52,30,15,15)
        painter.end()


class ChannelCells(W.QStyledItemDelegate):
    """The actual text and check state are shown by the cell widgets."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option,index)
        option.text=""
        option.features &= ~W.QStyleOptionViewItem.HasCheckIndicator


class ChannelPage:
    def build_channels(self):
        from .desktop import button, combo, label, row, table
        box = self.page("", "")
        self.detected = label("")
        box.addWidget(self.detected)
        self.channels = table("Name","Low","High","Tint","Use","Colour","Order")
        self.channel_cells=ChannelCells(self.channels)
        for column in (0,4):
            self.channels.setItemDelegateForColumn(column,self.channel_cells)
        self.channels.itemChanged.connect(self.sync_channel_row)
        self.channels.itemChanged.connect(self.changed)
        self.channels.setMaximumWidth(800)
        header = self.channels.horizontalHeader()
        for index, logical in enumerate((4,0,5,3,6,1,2)):
            header.moveSection(header.visualIndex(logical), index)
        for col, width in ((3,65),(4,98),(5,116),(6,100)):
            header.setSectionResizeMode(col,W.QHeaderView.Fixed)
            self.channels.setColumnWidth(col,width)
        self.channels.verticalHeader().setDefaultSectionSize(52)
        box.addWidget(self.channels, 2)
        box.addStretch(1)
        self.channels.setMinimumWidth(495)
        self.contrast_title = label("")
        self.sliders = []
        self.limit_edits = []
        self.range_controls = W.QWidget()
        contrast = W.QVBoxLayout(self.range_controls)
        contrast.setContentsMargins(0,0,0,0)
        contrast.addWidget(self.contrast_title)
        for col, text in enumerate(("Low","High"),1):
            slider = W.QSlider(Qt.Horizontal)
            slider.setRange(0,1000)
            slider.setAccessibleName(text+" display limit")
            slider.valueChanged.connect(partial(self.adjust_limit,col))
            slider.sliderReleased.connect(self.finish_drag)
            self.sliders.append(slider)
            value=W.QLineEdit()
            value.setAccessibleName(text+" display value")
            value.setFixedWidth(145)
            value.textEdited.connect(partial(self.edit_limit,col))
            self.limit_edits.append(value)
            contrast.addLayout(row(W.QLabel(text),slider,value))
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
            fields = [s.strip() for s in fields]
            omit = {"Filename","File","image","FPBMetadataVersion"}
            if "FPBMetadataVersion" in fields:
                omit.update(("Group","Subject","Section","Use"))
            self.stat_column.addItems([s for s in fields if s and s not in omit])
            self.stat_file.setText(path)
        except (OSError, csv.Error, UnicodeError) as e:
            self.error(e)

    def edit_loading_channels(self):
        """Collect names and colours without touching the analysis in progress."""
        from .desktop import button
        dialog = getattr(self,"early_dialog",None)
        if dialog is not None:
            dialog.show()
            dialog.raise_()
            return
        dialog = self.early_dialog = W.QDialog(self)
        dialog.setWindowTitle("Set up channels")
        box = W.QVBoxLayout(dialog)
        box.addWidget(W.QLabel("Edit channel names and colours while the remaining images load."))
        table = W.QTableWidget(self.early_count,3)
        self.early_table = table
        table.setHorizontalHeaderLabels(["Channel", "Name", "Colour"])
        table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        table.verticalHeader().hide()
        dialog.resize(500,min(580,165+45*self.early_count))
        box.addWidget(table)
        for i in range(self.early_count):
            table.setCellWidget(i,0,W.QLabel(f"  C{i+1}"))
            field = W.QLineEdit()
            field.setPlaceholderText("Keep original")
            table.setCellWidget(i,1,field)
            swatch = W.QPushButton("Keep original")
            swatch.clicked.connect(partial(self.early_color,swatch))
            table.setCellWidget(i,2,swatch)
        self.early_warning = W.QLabel()
        box.addWidget(self.early_warning)
        box.addWidget(button("Apply",self.stage_channels))
        dialog.show()

    def early_color(self,swatch):
        from PySide6.QtGui import QColor
        color = W.QColorDialog.getColor(QColor(swatch.property("rgb") or "#ffffff"), self.early_dialog)
        if color.isValid():
            swatch.setProperty("rgb",color.name())
            swatch.setStyleSheet(f"background:{color.name()}")
            swatch.setText("")

    def stage_channels(self):
        edits = [(self.early_table.cellWidget(i,1).text().strip(),
                  self.early_table.cellWidget(i,2).property("rgb")) for i in range(self.early_count)]
        names = [name.casefold() for name,_ in edits if name]
        if len(set(names)) != len(names) or "merge" in names:
            self.early_warning.setText("Give each channel a unique name. Merge is reserved.")
            return
        self.early_edits = edits
        self.early_dialog.hide()
        if not self.load_failed and self.base is not None:
            self.apply_early_channels()
            self.changed()

    def apply_early_channels(self):
        for index,(name,color) in enumerate(self.early_edits):
            if name:
                self.channels.item(index,0).setText(name)
                self.channels.cellWidget(index,0).setText(name)
            if color:
                self.color(index,color)
        self.early_edits = []

    def init_channels(self, saved=None):
        from .desktop import cell, button, combo
        names = list(self.base.ranges)
        # Qt defers deletion of replaced cell widgets until the next event loop.
        for i in range(self.channels.rowCount()):
            for col in (0,3,4,5,6):
                old = self.channels.cellWidget(i,col)
                if old is not None:
                    old.hide()
        self.channels.setRowCount(0)
        self.channels.setRowCount(len(names))
        self.channels.setMaximumHeight(62+52*max(2,len(names)))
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
            name_item=cell(("Red","Green","Blue")[j] if copies else title,False)
            self.channels.setItem(j,0,name_item)
            editor=ChannelName(self.channels,j,name_item.text())
            editor.setAccessibleName(f"C{j+1} channel name")
            editor.textEdited.connect(partial(self.rename_channel,j))
            self.channels.setCellWidget(j,0,editor)
            enabled = cell(f"C{j+1}",False)
            enabled.setCheckState(Qt.Checked)
            self.channels.setItem(j,4,enabled)
            switch=ChannelSwitch(enabled.text())
            switch.setAccessibleName(f"Include C{j+1}")
            switch.setChecked(True)
            switch.toggled.connect(partial(self.toggle_channel,j))
            self.channels.setCellWidget(j,4,switch)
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

    def edit_limit(self,column,text):
        if getattr(self,"slider_channel",-1)>=0:
            self.channels.item(self.slider_channel,column).setText(text)

    def sync_channel_row(self,item):
        widget=self.channels.cellWidget(item.row(),item.column())
        if widget is None:
            return
        if item.column()==0 and widget.text()!=item.text():
            widget.setText(item.text())
        elif item.column()==4:
            previous=widget.blockSignals(True)
            widget.setChecked(item.checkState()==Qt.Checked)
            widget.blockSignals(previous)

    def rename_channel(self,j,text):
        self.channels.setCurrentCell(j,0)
        self.channels.item(j,0).setText(text)

    def toggle_channel(self,j,enabled):
        self.channels.item(j,4).setCheckState(Qt.Checked if enabled else Qt.Unchecked)
        self.channels.setCurrentCell(self.inspected_channel(j),4)

    def inspected_channel(self, preferred):
        if preferred>=0 and self.channels.item(preferred,4).checkState()==Qt.Checked:
            return preferred
        header=self.channels.verticalHeader()
        for position in range(header.count()):
            j=header.logicalIndex(position)
            if self.channels.item(j,4).checkState()==Qt.Checked:
                return j
        return -1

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
        values = read_statistic(path, column, data.image.unique(),sources=self.base.images)
        data["guiding_value"] = data.image.map(values)
        return data.assign(brightest_mean=data.guiding_value)
