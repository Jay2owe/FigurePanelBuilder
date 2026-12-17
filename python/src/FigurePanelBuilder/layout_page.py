"""Group placement, headings, annotations and per-source calibration."""
from math import isfinite
from PySide6 import QtWidgets as W
from PySide6.QtCore import QSignalBlocker

CORNERS = ["Bottom right", "Bottom left", "Top left", "Top right"]


class LayoutPage:
    def build_layout(self):
        from .desktop import button, combo, row, table
        box = self.page("Group rows", "")
        box.setSpacing(3)
        box.parentWidget().setStyleSheet(
            "QPushButton, QComboBox, QSpinBox, QLineEdit { padding: 2px 4px; }"
            "QHeaderView::section { padding: 4px; }")
        self.rows = table("Source", "Row label", "Group", "Row")
        self.rows.setMinimumHeight(96)
        self.rows.verticalHeader().setDefaultSectionSize(31)
        self.rows.horizontalHeader().setSectionResizeMode(3, W.QHeaderView.ResizeToContents)
        self.rows.itemChanged.connect(self.edit_row_label)
        self.rows.currentCellChanged.connect(self.pick_group)
        box.addWidget(self.rows, 1)
        box.addLayout(row(button("Move up", lambda:self.move_row(-1)),
                          button("Move down", lambda:self.move_row(1)),
                          button("Row +", lambda:self.shift_group(1)),
                          button("Row −", lambda:self.shift_group(-1))))
        box.addLayout(row(button("All in one row", lambda:self.group_rows(True)),
                          button("One group per row", lambda:self.group_rows(False))))
        self.group_name = combo([])
        self.heading_text = W.QLineEdit()
        self.align = combo(["Left", "Middle", "Right"])
        self.group_name.currentTextChanged.connect(self.show_heading)
        self.heading_text.textEdited.connect(self.edit_heading)
        self.align.currentTextChanged.connect(self.edit_heading)
        box.addLayout(row(W.QLabel("Group"), self.group_name, self.align))
        box.addLayout(row(W.QLabel("Text"), self.heading_text, button("Use original",self.reset_heading)))
        self.show_bar = W.QCheckBox("Scale bar")
        self.show_bar.toggled.connect(self.changed)
        self.pixel = W.QLineEdit()
        self.length_menu = combo(["10","20","25","50","100","200","500"])
        self.length_menu.setEditable(True)
        self.length_menu.setInsertPolicy(W.QComboBox.NoInsert)
        self.length_menu.setAccessibleName("Scale bar length in micrometres")
        self.length_menu.setMaximumWidth(84)
        self.length = self.length_menu.lineEdit()
        self.bar_corner = combo(CORNERS)
        self.bar_corner.currentIndexChanged.connect(self.changed)
        for field in (self.pixel,self.length):
            field.textChanged.connect(self.changed)
        box.addLayout(row(self.show_bar, self.length_menu, W.QLabel("µm"), self.bar_corner))
        box.addLayout(row(W.QLabel("Pixel size (µm/px)"),self.pixel))
        self.width_px = self.number(96,4096,220)
        self.gap = self.number(0,160,4)
        box.addLayout(row(W.QLabel("Cell size (px)"),self.width_px,W.QLabel("Gap"),self.gap))
        from .editors import Editor
        self.fields = {}
        self.field_defaults = {}
        self.dialogs = {}
        for title, settings in [
            ("Spacing", [("row_gap","Row gap",8),("group_gap","Group column gap",12),("margin","Margin",6)]),
            ("External labels", [("groups","Show group names",True),("heading","Group size",15),
                                 ("channels","Show channel names",True),("channel","Channel size",16),
                                 ("channel_rotation","Orientation",["Horizontal","Rotate left","Rotate right"]),
                                 ("header_gap","Header distance",4),
                                 ("subject_rotation","Row orientation",["Horizontal","Rotate left","Rotate right"]),
                                 ("label_gap","Row distance",6),
                                 ("subjects","Show subject and section",True),("subject","Subject size",14)]),
            ("Annotations", [("mode","Mode",["None","Channel name","Image name","Group + subject","Custom"]),
                             ("custom","Custom text","{channel}"),("note_corner","Label position",CORNERS[2:]+CORNERS[:2]),
                             ("annotation_size","Font (px)",18),("ink","Colour",["white","black","yellow"]),
                             ("thickness","Bar thickness",6),("snap","Snap dragged objects to corners",True)])]:
            dialog = Editor(self,title)
            self.dialogs[title] = dialog
            form = dialog.form
            for key, label, default in settings:
                if isinstance(default,bool):
                    field = W.QCheckBox()
                    field.setChecked(default)
                    field.toggled.connect(self.changed)
                elif isinstance(default,list):
                    field = combo(default)
                    field.currentIndexChanged.connect(self.changed)
                elif isinstance(default,str):
                    field = W.QLineEdit(default)
                    field.textChanged.connect(self.changed)
                    field.setToolTip("Use {channel}, {image}, {group}, {subject} or {section}.")
                else:
                    low = 0 if title=="Spacing" or key.endswith("_gap") else 1
                    limits = {"annotation_size":(8,96), "thickness":(1,30)}
                    if title=="External labels":
                        limits[key] = (0,200) if key.endswith("_gap") else (6,96)
                    field = self.number(*limits.get(key,(low,128)),default)
                self.fields[key] = field
                self.field_defaults[key] = default
                if title=="External labels" or key=="margin":
                    continue
                if title=="Spacing":
                    dialog.add_slider(label,field)
                elif key=="note_corner":
                    field.setParent(dialog)
                    field.hide()
                    form.addRow(label,dialog.corner_control("note",field))
                elif key not in {"snap","thickness"}:
                    form.addRow(label,field)
            dialog.complete()
        self.fields["note_corner"].currentTextChanged.connect(lambda: self.free_positions.pop("note",None))
        self.bar_corner.currentTextChanged.connect(lambda: self.free_positions.pop("bar",None))
        self.bar_corner.activated.connect(lambda: self.dialogs["Annotations"].set_corner("bar",self.bar_corner,self.bar_corner.currentIndex()))
        box.addLayout(row(button("Spacing…",self.dialogs["Spacing"].show),
                          button("External labels…",self.dialogs["External labels"].show)))
        box.addLayout(row(button("Annotations…",self.dialogs["Annotations"].show),
                          button("Calibration…",self.calibrate)))
        self.reset_layout()

    def reset_layout(self):
        self.free_positions, self.label_text = {}, {}
        self.headings, self.assignments, self.calibration = {}, {}, {}
        self.group_name.clear()
        self.width_px.setValue(220)
        self.gap.setValue(4)
        self.bar_corner.setCurrentIndex(0)
        for key,field in self.fields.items():
            value = self.field_defaults[key]
            if isinstance(value,bool):
                field.setChecked(value)
            elif isinstance(value,list):
                field.setCurrentIndex(1 if key=="mode" else 0)
            elif isinstance(value,str):
                field.setText(value)
            else:
                field.setValue(value)

    def edit_row_label(self,item):
        if not self.updating and item.column()==1:
            name = self.rows.item(item.row(),0).text()
            self.captions[name] = item.text() or name
            self.changed()

    def row_label(self,name):
        text = self.captions[name]
        return self.row_defaults.get(name,name) if text==name else text

    def pick_group(self, i, *_):
        item = self.rows.item(i,2)
        if item:
            self.group_name.setCurrentText(item.text())

    def show_heading(self, group):
        title, align = self.headings.get(group, (group, "Left"))
        self.heading_text.setText(title)
        with QSignalBlocker(self.align):
            self.align.setCurrentText(align)

    def reset_heading(self):
        group = self.group_name.currentText()
        self.headings.pop(group, None)
        self.show_heading(group)
        self.changed()

    def edit_heading(self, *_):
        group = self.group_name.currentText()
        if group:
            self.headings[group] = (self.heading_text.text(), self.align.currentText())
            self.changed()

    def shift_group(self, delta):
        group = self.group_name.currentText()
        if group in self.assignments:
            self.assignments[group] = max(1,self.assignments[group]+delta)
            self.changed()

    def group_rows(self, together):
        self.assignments = {self.group_name.itemText(i): 1 if together else i+1
                            for i in range(self.group_name.count())}
        self.changed()

    def arrangement(self, data, selected):
        from .desktop import cell
        mapping = data.set_index("image").group.to_dict()
        groups = list(dict.fromkeys(str(mapping[n]) for n in selected))
        if groups != [self.group_name.itemText(i) for i in range(self.group_name.count())]:
            self.group_name.clear()
            self.group_name.addItems(groups)
            self.pick_group(self.rows.currentRow())
        for i, group in enumerate(groups):
            self.assignments.setdefault(group, i+1)
        for i,name in enumerate(selected):
            group = str(mapping[name])
            self.rows.setItem(i,2,cell(group,False))
            self.rows.setItem(i,3,cell(self.assignments[group],False))
        design = {}
        for key, field in self.fields.items():
            if isinstance(field,W.QCheckBox):
                design[key] = field.isChecked()
            elif isinstance(field,W.QSpinBox):
                design[key] = field.value()
            elif isinstance(field,W.QComboBox):
                design[key] = field.currentText()
            else:
                design[key] = field.text()
        design["annotation"] = ["","{channel}","{group} {subject} {section}","{group} {subject}",design["custom"] or "{channel}"][self.fields["mode"].currentIndex()]
        return dict(design, free_positions=dict(self.free_positions), label_text=dict(self.label_text), rows={g:self.assignments[g] for g in groups},
                    headings={g:self.headings[g] for g in groups if g in self.headings},
                    bar_corner=self.bar_corner.currentText(),
                    calibration={n:self.calibration[n] for n in selected if n in self.calibration})

    def calibrate(self):
        from .desktop import button, cell, label, row, table
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Edit calibration")
        dialog.resize(690,min(580,195+35*self.rows.rowCount()))
        box = W.QVBoxLayout(dialog)
        box.addWidget(label("Original pixels in µm before rotation. Leave both cells blank for the shared size or embedded metadata."))
        grid = table("Selected source", "Width (µm/px)", "Height (µm/px)")
        names = [self.rows.item(i,0).text() for i in range(self.rows.rowCount())]
        grid.setMinimumHeight(65+35*min(len(names),8))
        grid.setRowCount(len(names))
        grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.Stretch)
        for col in (1,2):
            grid.horizontalHeader().setSectionResizeMode(col,W.QHeaderView.Fixed)
            grid.setColumnWidth(col,155)
        rows = {self.meta.item(i,0).text():i for i in range(self.meta.rowCount())}
        for i,name in enumerate(names):
            group,subject = [self.meta.item(rows[name],j).text() for j in (1,2)]
            grid.setItem(i,0,cell(f"{group} / {subject} — {name}",False))
            for j,value in enumerate(self.calibration.get(name,("","")),1):
                entry = cell(value)
                embedded = self.base.settings.get("embedded_pixel_sizes_um",{}).get(name)
                if embedded:
                    entry.setToolTip(f"Embedded size {embedded[j-1]:g} µm/px")
                grid.setItem(i,j,entry)
        box.addWidget(grid)
        warning = label("")
        box.addWidget(warning)

        def apply():
            values = {n:pair for n,pair in self.calibration.items() if n not in names}
            for i,name in enumerate(names):
                pair = [grid.item(i,j).text().strip() for j in (1,2)]
                if any(pair):
                    try:
                        numbers = tuple(map(float,pair))
                        if not all(isfinite(x) and x>0 for x in numbers):
                            raise ValueError
                    except ValueError:
                        warning.setText(f"Enter two positive pixel sizes for {name}.")
                        return
                    values[name] = numbers
            self.calibration = values
            self.changed()
            dialog.accept()
        box.addLayout(row(button("Cancel",dialog.reject),button("Apply",apply,True)))
        dialog.exec()
        dialog.deleteLater()

    def calibration_pair(self,name):
        pair = self.calibration.get(name)
        if not pair and self.pixel.text().strip():
            size = float(self.pixel.text())
            if not isfinite(size) or size<=0:
                raise ValueError("Enter a positive pixel size in Layout.")
            pair = (size,size)
        if not pair:
            pair = self.base.settings.get("embedded_pixel_sizes_um",{}).get(name)
        if pair and self.orientations.get(name) in ("rotate-left","rotate-right","transpose","anti-transpose"):
            return pair[::-1]
        return pair

    def pixel_sizes(self, selected):
        values = {}
        for name in selected:
            pair = self.calibration_pair(name)
            if not pair:
                raise ValueError(f"Set the pixel size for {name} in Layout.")
            values[name] = pair[0]
        return values
