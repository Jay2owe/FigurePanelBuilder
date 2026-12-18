"""Group placement, headings, annotations and per-source calibration."""
from math import isfinite
from PySide6 import QtWidgets as W
from PySide6.QtCore import QSignalBlocker, QItemSelectionModel, Qt

CORNERS = ["Bottom right", "Bottom left", "Top left", "Top right"]


class LayoutPage:
    def build_layout(self):
        from .desktop import button, combo, row, table
        box = self.page("", "")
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
        self.group_list = W.QListWidget()
        self.group_list.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.group_list.setAccessibleName("Group rows")
        self.group_list.currentItemChanged.connect(self.focus_layout_group)
        self.row_tabs = W.QTabWidget()
        self.row_tabs.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Ignored)
        self.row_tabs.setMinimumHeight(130)
        self.row_tabs.addTab(self.group_list, "Group rows")
        self.row_tabs.addTab(self.rows, "Images and labels")
        box.addWidget(self.row_tabs,1)
        self.row_hint = W.QLabel()
        self.row_hint.setWordWrap(True)
        def update_hint(index):
            self.row_hint.setText("Use Row + or Row − to change assigned rows."
                                  if index==0 else "Double-click a row label to edit it.")
        self.row_tabs.currentChanged.connect(update_hint)
        update_hint(0)
        box.addWidget(self.row_hint)
        box.addLayout(row(button("Move up", lambda:self.move_layout(-1)),
                          button("Move down", lambda:self.move_layout(1)),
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
        box.addLayout(row(W.QLabel("Group"), self.group_name, W.QLabel("Alignment"), self.align))
        box.addLayout(row(W.QLabel("Text"), self.heading_text, button("Use original",self.reset_heading)))
        self.show_bar = W.QCheckBox("Scale bar")
        self.show_bar.toggled.connect(self.changed)
        self.pixel = W.QLineEdit()
        self.length_menu = combo(["10","20","25","50","100","200","500"])
        self.length_menu.setEditable(True)
        self.length_menu.setInsertPolicy(W.QComboBox.NoInsert)
        self.length_menu.setAccessibleName("Scale bar length in micrometres")
        self.length_menu.setMinimumContentsLength(11)
        self.length_menu.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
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
                    field.setToolTip("Use {channel}, {output}, {image}, {group}, {subject} or {section}.")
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
        self.allow_partial_bars = True
        self.free_positions, self.label_text = {}, {}
        self.headings, self.assignments, self.calibration = {}, {}, {}
        self.group_list.clear()
        self.row_tabs.setCurrentIndex(0)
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
        if item and not self.updating:
            group = item.text()
            self.group_name.setCurrentText(group)
            with QSignalBlocker(self.group_list):
                self.group_list.setCurrentRow(self.group_name.findText(group),QItemSelectionModel.ClearAndSelect)

    def focus_layout_group(self, item, *_):
        if item is None or self.updating:
            return
        group = item.data(Qt.UserRole)
        self.group_name.setCurrentText(group)
        with QSignalBlocker(self.rows):
            for i in range(self.rows.rowCount()):
                if self.rows.item(i,2).text()==group:
                    self.rows.setCurrentCell(i,0)
                    break
        self.navigate()

    def sync_group_list(self, groups):
        selected = {item.data(Qt.UserRole) for item in self.group_list.selectedItems()}
        current = self.group_list.currentItem()
        group = current.data(Qt.UserRole) if current else None
        if group not in groups:
            group = groups[0] if groups else None
            selected = {group}
        rebuilt = [self.group_list.item(i).data(Qt.UserRole) for i in range(self.group_list.count())]!=groups
        with QSignalBlocker(self.group_list):
            if rebuilt:
                self.group_list.clear()
                for name in groups:
                    item = W.QListWidgetItem(self.group_list)
                    item.setData(Qt.UserRole,name)
                if groups:
                    self.group_list.setCurrentRow(groups.index(group))
                for i,name in enumerate(groups):
                    self.group_list.item(i).setSelected(name in selected)
            for i,name in enumerate(groups):
                self.group_list.item(i).setText(f"Row {self.assignments[name]}    {name}")
        if group and self.row_tabs.currentIndex()==0 and (rebuilt or self.group_name.currentText()==group):
            self.group_name.setCurrentText(group)
            if self.rows.currentRow()>=0 and self.rows.item(self.rows.currentRow(),2).text()!=group:
                with QSignalBlocker(self.rows):
                    index = next(i for i in range(self.rows.rowCount()) if self.rows.item(i,2).text()==group)
                    self.rows.setCurrentCell(index,0)

    def move_element(self, target, delta, end):
        if self.job or self.result is None or self.pages.currentIndex()!=3:
            return
        key, bounds, panel = target
        if key == "panel":
            names = [self.rows.item(i,0).text() for i in range(self.rows.rowCount())]
            for name,(x,y,r,b) in self.preview.panels:
                if x <= end.x() < r and y <= end.y() < b and name != panel:
                    self.rows.setCurrentCell(names.index(panel),0)
                    self.move_row(names.index(name)-names.index(panel))
                    return
            return
        x,y,width,height = bounds
        if panel is None:
            dx,dy = self.free_positions.get(key,(0,0))
            size = self.layout_image.size
            dx += max(-x,min(delta.x(),size[0]-x-width))
            dy += max(-y,min(delta.y(),size[1]-y-height))
            self.free_positions[key] = (round(dx),round(dy))
        else:
            left,top,w,h = panel
            self.free_positions[key] = (max(0,min(1,(x+delta.x()-left)/w)),
                                        max(0,min(1,(y+delta.y()-top)/h)))
        self.changed()

    def reset_positions(self):
        self.free_positions.clear()
        self.changed()

    def move_layout(self, delta):
        if self.row_tabs.currentIndex()==1:
            return self.move_row(delta)
        i = self.group_list.currentRow()
        j = i+delta
        if i<0 or not 0<=j<self.group_list.count():
            return
        groups = [self.group_list.item(k).data(Qt.UserRole) for k in range(self.group_list.count())]
        groups[i],groups[j] = groups[j],groups[i]
        # Move alternative sections with their group so changing picks keeps the layout.
        rank = {group:k for k,group in enumerate(groups)}
        by_name = self.layout_groups
        members = [n for n in self.order if by_name.get(n) in rank]
        names = iter(sorted(members,key=lambda n:rank[by_name[n]]))
        self.order = [next(names) if by_name.get(n) in rank else n for n in self.order]
        self.sync_group_list(groups)
        self.changed()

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
        groups = ([item.data(Qt.UserRole) for item in self.group_list.selectedItems()]
                  if self.row_tabs.currentIndex()==0 else [self.group_name.currentText()])
        for group in groups:
            if group in self.assignments:
                self.assignments[group] = max(1,self.assignments[group]+delta)
        self.changed()

    def group_rows(self, together):
        self.assignments = {self.group_list.item(i).data(Qt.UserRole): 1 if together else i+1
                            for i in range(self.group_list.count())}
        self.changed()

    def arrangement(self, data, selected):
        from .desktop import cell
        mapping = data.set_index("image").group.to_dict()
        self.layout_groups = {name:str(group) for name,group in mapping.items()}
        groups = list(dict.fromkeys(str(mapping[n]) for n in selected))
        if groups != [self.group_name.itemText(i) for i in range(self.group_name.count())]:
            active = self.group_name.currentText()
            self.group_name.clear()
            self.group_name.addItems(groups)
            if active in groups:
                self.group_name.setCurrentText(active)
            self.show_heading(self.group_name.currentText())
        for i, group in enumerate(groups):
            self.assignments.setdefault(group, i+1)
        for i,name in enumerate(selected):
            group = str(mapping[name])
            self.rows.setItem(i,2,cell(group,False))
            self.rows.setItem(i,3,cell(self.assignments[group],False))
        self.sync_group_list(groups)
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
        from .layout import format_length, overview_geometry, overview_bar, bar_placement
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Edit calibration")
        dialog.resize(min(960,self.screen().availableGeometry().width()-40),min(580,195+35*self.rows.rowCount()))
        box = W.QVBoxLayout(dialog)
        box.addWidget(label("Original pixels in µm before rotation. Leave both cells blank for the shared size or embedded metadata."))
        grid = table("Selected source", "Width (µm/px)", "Height (µm/px)", "Original size (µm/px)", "Bar width")
        grid.horizontalHeader().setSectionResizeMode(4,W.QHeaderView.Fixed)
        grid.setColumnWidth(4,106)
        grid.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.Fixed)
        grid.setColumnWidth(3,190)
        names = [self.rows.item(i,0).text() for i in range(self.rows.rowCount())]
        grid.setMinimumHeight(65+35*min(len(names),8))
        grid.setRowCount(len(names))
        grid.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.Stretch)
        for col in (1,2):
            grid.horizontalHeader().setSectionResizeMode(col,W.QHeaderView.Fixed)
            grid.setColumnWidth(col,114)
        rows = {self.meta.item(i,0).text():i for i in range(self.meta.rowCount())}
        for i,name in enumerate(names):
            group,subject = [self.meta.item(rows[name],j).text() for j in (1,2)]
            source = cell(f"{group} / {subject} — {name}",False)
            source.setToolTip(source.text())
            grid.setItem(i,0,source)
            for j,value in enumerate(self.calibration.get(name,("","")),1):
                entry = cell(value)
                embedded = self.base.settings.get("embedded_pixel_sizes_um",{}).get(name)
                if embedded:
                    entry.setToolTip(f"Embedded size {format_length(embedded[j-1])} µm/px")
                grid.setItem(i,j,entry)
        box.addWidget(grid)
        partial = W.QCheckBox("Omit scale bars on images without calibration or where the bar does not fit")
        partial.setChecked(self.allow_partial_bars)
        box.addWidget(partial)
        warning = label("")
        box.addWidget(warning)

        def entered(i):
            pair = [grid.item(i,j).text().strip() for j in (1,2)]
            if not any(pair):
                return None,None
            numbers = []
            for column,text in enumerate(pair,1):
                try:
                    value = float(text)
                except ValueError:
                    return None,column
                if not isfinite(value) or value<=0:
                    return None,column
                numbers.append(value)
            return tuple(numbers),None

        def bar_width(name,pair):
            if not self.show_bar.isChecked():
                return "Off"
            if not pair:
                return "Needs size"
            try:
                length = float(self.length.text())
                if not isfinite(length) or length<=0:
                    raise ValueError
            except ValueError:
                return "Check length"
            shape = self.base.images[name].shape[-2:]
            if self.swaps_axes(name):
                shape,pair = shape[::-1],pair[::-1]
            size = self.fields["annotation_size"].value()
            width,height,style,inset = overview_geometry(shape,self.width_px.value(),size)
            pixels = overview_bar(shape[1],pair[0],length,width,inset)
            if pixels is None or bar_placement(width,height,style,inset,pixels,length,size,
                    self.fields["thickness"].value(),self.bar_corner.currentText(),self.free_positions.get("bar")) is None:
                return "Does not fit"
            return f"{pixels} px"

        def update_size(i, column):
            if column not in (1,2):
                return
            pair,invalid = entered(i)
            if invalid:
                text = "Enter two positive sizes"
            else:
                try:
                    pair,source = self.original_calibration(names[i],pair)
                except ValueError:
                    pair = None
                    text = "Invalid shared size"
                else:
                    text = (f"{format_length(pair[0])} × {format_length(pair[1])} · {source}"
                            if pair else "Missing pixel size")
            grid.setItem(i,3,cell(text,False))
            grid.setItem(i,4,cell(bar_width(names[i],None if invalid else pair),False))
            warning.clear()

        for i in range(len(names)):
            update_size(i,1)
        grid.cellChanged.connect(update_size)

        def apply():
            values = {n:pair for n,pair in self.calibration.items() if n not in names}
            for i,name in enumerate(names):
                pair,invalid = entered(i)
                if invalid:
                    warning.setText(f"Enter two positive pixel sizes for {name}.")
                    grid.setCurrentCell(i,invalid)
                    grid.setFocus()
                    return
                if pair:
                    values[name] = pair
            self.allow_partial_bars = partial.isChecked()
            self.calibration = values
            self.changed()
            dialog.accept()
        box.addLayout(row(button("Cancel",dialog.reject),button("Apply",apply,True)))
        dialog.exec()
        dialog.deleteLater()

    def original_calibration(self,name,override):
        if override:
            return override,"Manual"
        if self.pixel.text().strip():
            try:
                size = float(self.pixel.text())
                if not isfinite(size) or size<=0:
                    raise ValueError
            except ValueError:
                raise ValueError("Enter a positive pixel size in Layout.") from None
            return (size,size),"Shared"
        return self.base.settings.get("embedded_pixel_sizes_um",{}).get(name),"Embedded"

    def swaps_axes(self,name):
        return self.orientations.get(name) in ("rotate-left","rotate-right","transpose","anti-transpose")

    def calibration_pair(self,name):
        pair,_ = self.original_calibration(name,self.calibration.get(name))
        if pair and self.swaps_axes(name):
            return pair[::-1]
        return pair

    def pixel_sizes(self, selected):
        values = {}
        missing = []
        for name in selected:
            pair = self.calibration_pair(name)
            if not pair:
                missing.append(name)
            else:
                values[name] = pair[0]
        if missing and self.allow_partial_bars:
            values.update(dict.fromkeys(missing))
        elif missing:
            more = f" and {len(missing)-1} more" if len(missing)>1 else ""
            raise ValueError(f"Missing pixel size for {missing[0]}{more}. Open Layout → Calibration or turn off Scale bar.")
        return values
