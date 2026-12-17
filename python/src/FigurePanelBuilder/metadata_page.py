"""Source table and labelling tools shared by the desktop wizard and projects."""
import csv
from pathlib import Path
import re

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor

from .sources import SUFFIXES
from .metadata_csv import restore, write_labels, use_image, name_lookup

FIELDS = ("Group", "Subject", "Section")


def image_stem(name):
    path = Path(name)
    return path.stem if path.suffix.lower() in SUFFIXES else path.name


def tokens(name, separator):
    return [part.strip() for part in image_stem(name).split(separator) if part.strip()]


def parse_names(names, separator, roles):
    if "Group" not in roles:
        raise ValueError("Choose a Group field above the table.")
    rows = []
    for name in names:
        values = tokens(name, separator)
        if any(role != "--" for role in roles[len(values):]):
            raise ValueError(f"{name} has too few fields. Choose another separator or edit labels directly.")
        group, subject, section = [
            separator.join(v for v, role in zip(values, roles) if role == key)
            for key in FIELDS
        ]
        rows.append((group, subject or image_stem(name), section))
    return rows


def parse_regex(names, pattern, groups):
    regex = re.compile(pattern)
    if not 1 <= groups[0] <= regex.groups or any(n < 0 or n > regex.groups for n in groups):
        raise ValueError("Check the capture numbers. Use 0 to omit Subject or Section.")
    rows = []
    for name in names:
        match = regex.fullmatch(Path(name).name)
        if not match:
            raise ValueError(f"The pattern did not match {name}.")
        group, subject, section = [match.group(i) or "" if i else "" for i in groups]
        rows.append((group, subject or image_stem(name), section))
    return rows


def read_labels(path, names):
    lookup = name_lookup(names)
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        rows = {}
        for row in reader:
            entry = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            for key in ("image","file","group","subject","section"):
                if key in entry:
                    entry[key] = restore(entry[key],entry.get("fpbmetadataversion")).strip()
            key = entry.get("image") or entry.get("file") or ""
            name = lookup.get(key.replace("\\","/"))
            if name is None:
                raise ValueError(f"Unknown or ambiguous image: {key}. Include its subfolder and file extension.")
            use = use_image(entry.get("use","yes"))
            if not name or name in rows or (use and (not entry.get("subject") or not entry.get("group"))):
                raise ValueError("Provide unique image names and label each included group and subject.")
            rows[name] = (entry.get("group",""),entry.get("subject",""),entry.get("section",""),use)
    if set(rows) != set(names):
        raise ValueError("Match every image exactly once, including any subfolder and file extension.")
    return [rows[name] for name in names]


class MetadataPage:
    def build_metadata(self):
        from .desktop import button, combo, label, row, table
        box = self.page("", "")
        self.folder = W.QLineEdit()
        self.folder.setPlaceholderText("Choose an image folder")
        self.folder.returnPressed.connect(self.load_typed_folder)
        self.recursive = W.QCheckBox("Include subfolders")
        self.recursive.clicked.connect(self.reload_folder)
        box.addLayout(row(W.QLabel("Folder"), self.folder, button("Browse", self.open_folder),
                          self.recursive, button("Open image", self.open_file),
                          button("Use demo", lambda: self.load(None))))
        self.source_sets = W.QComboBox()
        self.source_sets.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source_sets.setMinimumContentsLength(24)
        self.source_sets.activated.connect(self.switch_sources)
        self.source_notice = label("")
        self.screening = W.QWidget()
        screening = row(self.source_notice,self.source_sets)
        screening.setContentsMargins(0,0,0,0)
        screening.setStretch(0,1)
        self.screening.setLayout(screening)
        self.screening.hide()
        box.addWidget(self.screening)
        self.active_set = None
        self.strategy = W.QButtonGroup(self)
        sources = row(W.QLabel("Get labels from"))
        for i, (title, action) in enumerate(zip(("Filename", "Subfolder", "CSV"),
                                               (self.apply_tokens, self.from_parent, self.import_metadata))):
            radio = W.QRadioButton(title)
            self.strategy.addButton(radio, i)
            radio.clicked.connect(lambda checked, fn=action: fn())
            sources.addWidget(radio)
        self.strategy.button(0).setChecked(True)
        sources.addWidget(button("Advanced…", self.regex_dialog))
        sources.addStretch()
        self.axes = combo(["Auto","YX","CYX","ZYX","ZCYX","CZYX","YXC"])
        self.projection = combo([])
        sources.addWidget(W.QLabel("Axes"))
        sources.addWidget(self.axes)
        self.reload_button = button("Reload", self.reload)
        sources.addWidget(self.reload_button)
        box.addLayout(sources)
        self.separator = combo(["_", "-", ".", "space"])
        self.separator.currentIndexChanged.connect(self.resplit)
        split = row(W.QLabel("Split filename on"), self.separator)
        split.addStretch()
        box.addLayout(split)
        self.roles = []
        self.token_box = W.QHBoxLayout()
        box.addLayout(self.token_box)
        self.image_count = label("")
        box.addWidget(self.image_count)
        self.group_recovery = W.QWidget()
        recovery = W.QHBoxLayout(self.group_recovery)
        recovery.setContentsMargins(0,0,0,0)
        self.group_warning = W.QLabel()
        self.group_warning.setWordWrap(True)
        self.group_warning.setStyleSheet("color: #943616")
        self.edit_groups = button("Edit groups", self.edit_problem)
        self.one_group = button("Use all images as one group", self.use_one_group)
        recovery.addWidget(self.group_warning, 1)
        recovery.addWidget(self.edit_groups)
        recovery.addWidget(self.one_group)
        self.group_recovery.hide()
        box.addWidget(self.group_recovery)
        # Keep the original programmatic indexes for existing Python launchers.
        self.meta = table("File", "Group", "Subject", "Section", "Use")
        header = self.meta.horizontalHeader()
        header.moveSection(4,0)
        header.setSectionResizeMode(4, W.QHeaderView.Fixed)
        self.meta.setColumnWidth(4,52)
        self.meta.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.meta.verticalHeader().setDefaultSectionSize(27)
        self.meta.itemChanged.connect(self.metadata_changed)
        box.addWidget(self.meta, 1)
        self.bulk_field = combo(list(FIELDS))
        self.bulk_value = W.QLineEdit()
        self.bulk_scope = combo(["Selected rows", "All rows"])
        box.addLayout(row(W.QLabel("Bulk edit"), self.bulk_field, self.bulk_value, self.bulk_scope,
                          button("Apply", self.apply_bulk),
                          button("Tick selected", lambda: self.use_selected(True)),
                          button("Untick selected", lambda: self.use_selected(False))))
        bar = row(button("Quick grid", self.quick_grid))
        bar.addStretch()
        bar.addWidget(button("Import CSV", self.import_metadata))
        bar.addWidget(button("Export CSV", self.export_metadata))
        box.addLayout(bar)
        self.axes.currentIndexChanged.connect(self.source_changed)

    def choose_sources(self,source,reload,report):
        counts,copies = report
        original_count = len(counts)
        if copies:
            counts = dict(counts)
            counts[-1] = copies
            report = counts,copies
        self.source_sets.clear()
        self.source_sets.addItem("Choose a set of images…",None)
        for count,names in sorted(counts.items()):
            title = (f"{count} channel" + ("s" if count!=1 else "")) if count else "Microscope containers"
            if count==-1:
                title = "RGB copies only"
            self.source_sets.addItem(f"{title} ({len(names)})",count)
            self.source_sets.setItemData(self.source_sets.count()-1,"\n".join(names),Qt.ToolTipRole)
        notice = []
        if copies:
            notice.append("Left out one flattened colour copy." if len(copies)==1 else
                          f"Left out {len(copies)} flattened colour copies.")
        if original_count>1:
            notice.append("Load images with matching channel counts.")
        self.screening_text = " ".join(notice)
        self.source_notice.setText(self.screening_text)
        self.source_notice.setToolTip("\n".join(copies))
        self.source_sets.setVisible(len(counts)>1)
        self.screening.setVisible(bool(notice))
        self.source_report = report
        selected = self.source_sets.findData(self.active_set) if reload and self.active_set is not None else -1
        if selected<1 and original_count==1:
            selected = self.source_sets.findData(next(key for key in counts if key!=-1))
        if len(counts)==1:
            selected = 1
        self.source_sets.setCurrentIndex(max(0,selected))
        if selected<1:
            self.go(0)
            self.folder.setText(str(source))
            self.clear_inputs()
            if counts:
                self.source_label.setText("Choose a set")
                self.status.setStyleSheet("")
                self.status.setText("Choose a set of images above the table to continue.")
            else:
                self.reload_button.setText("Retry")
                self.error("Could not open images. No channel data found. Restore images and choose Retry or browse to another folder.")
            return
        self.load(source,reload,report)

    def clear_inputs(self):
        self.base = self.result = self.active_set = None
        self.meta.setRowCount(0)
        self.picks.setRowCount(0)
        self.rows.setRowCount(0)
        self.focus_image.clear()
        self.image_count.clear()
        self.rebuild_tokens()
        self.summary.clear()
        self.source_label.setText("No image loaded")
        self.inspect.setChecked(False)
        self.next.setEnabled(False)
        self.save_project_button.setEnabled(False)
        for step in self.steps[1:]:
            step.setEnabled(False)

    def switch_sources(self,index):
        if index>0:
            self.load(self.source,False,self.source_report)
        elif self.active_set is not None:
            self.source_sets.setCurrentIndex(self.source_sets.findData(self.active_set))

    def load_typed_folder(self):
        value = self.folder.text().strip().strip('"')
        if value:
            self.load(Path(value).expanduser())

    def reload_folder(self):
        if isinstance(self.source, (Path, str)) and Path(self.source).is_dir():
            self.reload()

    def metadata_changed(self, *_):
        if self.updating:
            return
        self.update_counts()
        self.changed()

    def check_groups(self):
        labels = {}
        variants = {}
        for i in range(self.meta.rowCount()):
            if self.meta.item(i,4).checkState() == Qt.Checked:
                group, subject = (self.meta.item(i,j).text().strip() for j in (1,2))
                labels[i] = (group, subject)
                variants.setdefault(group.lower(), set()).add(group)
        conflicts = {g for values in variants.values() if len(values)>1 for g in values}
        missing = any(not g or not s for g,s in labels.values())
        message = ("Enter a group and subject for each image." if missing else
                   "Group names differ only by capitalisation. Use consistent spelling." if conflicts else "")
        self.first_problem = None
        with QSignalBlocker(self.meta):
            for i in range(self.meta.rowCount()):
                for j in (1,2):
                    bad = i in labels and (not labels[i][j-1] or (j==1 and labels[i][0] in conflicts))
                    item = self.meta.item(i,j)
                    if bad and self.first_problem is None:
                        self.first_problem = item
                    item.setData(Qt.BackgroundRole, QColor("#ffe2b8") if bad else None)
        self.group_warning.setText("One group relabels included images and keeps existing subject and section labels.")
        self.group_recovery.setVisible(bool(message))
        return message

    def edit_problem(self):
        if self.first_problem is not None:
            self.meta.setCurrentItem(self.first_problem)
            self.meta.scrollToItem(self.first_problem)
            self.meta.editItem(self.first_problem)

    def use_one_group(self):
        with QSignalBlocker(self.meta):
            for i in range(self.meta.rowCount()):
                if self.meta.item(i,4).checkState() != Qt.Checked:
                    continue
                self.meta.item(i,1).setText("All images")
                subject = self.meta.item(i,2)
                if not subject.text().strip():
                    subject.setText(image_stem(self.meta.item(i,0).text()))
        self.overrides.clear()
        self.metadata_changed()

    def update_counts(self):
        self.check_groups()
        names = self.included_names()
        groups = set()
        subjects = set()
        unassigned = 0
        for i in range(self.meta.rowCount()):
            if self.meta.item(i,4).checkState() == Qt.Checked:
                group = self.meta.item(i,1).text().strip()
                subject = self.meta.item(i,2).text().strip()
                if group:
                    groups.add(group)
                if subject:
                    subjects.add((group,subject))
                if not group or not subject:
                    unassigned += 1
        def count(number,noun):
            return f"{number} {noun}" + ("s" if number!=1 else "")
        self.image_count.setText(f"{len(names)} of {count(self.meta.rowCount(),'image')}   ·   "
                                 f"{count(len(groups),'group')}   ·   {count(len(subjects),'subject')}   ·   "
                                 f"{unassigned} unassigned")

    def included_names(self):
        return [self.meta.item(i,0).text() for i in range(self.meta.rowCount())
                if self.meta.item(i,4).checkState() == Qt.Checked]

    def init_metadata(self, previous, reload):
        from .desktop import cell
        for i, name in enumerate(self.base.images):
            section, included = previous.get(name, ("", "", "", True))[2:]
            self.meta.setItem(i,3,cell(section))
            use = cell("", False)
            use.setFlags(use.flags() | Qt.ItemIsUserCheckable)
            use.setCheckState(Qt.Checked if included else Qt.Unchecked)
            self.meta.setItem(i,4,use)
        self.folder.setText(str(self.source) if isinstance(self.source, (str, Path)) else "")
        if not reload:
            self.strategy.button(0).setChecked(True)
            self.separator.setCurrentIndex(0)
        self.rebuild_tokens()
        if not reload and len(self.roles)>1:
            try:
                labels = parse_names(self.base.images, self.delimiter(), [r.currentText() for r in self.roles])
            except ValueError:
                labels = []
            for i, fields in enumerate(labels):
                for j, value in enumerate(fields,1):
                    self.meta.item(i,j).setText(value)
        self.update_counts()

    def rebuild_tokens(self):
        from .desktop import combo
        while self.token_box.count():
            item = self.token_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.roles = []
        if not self.base:
            return
        sample = tokens(next(iter(self.base.images)), self.delimiter())
        for index, text in enumerate(sample):
            part = W.QWidget()
            stack = W.QVBoxLayout(part)
            stack.setContentsMargins(0,0,0,0)
            name = W.QLabel(text)
            name.setTextFormat(Qt.PlainText)
            name.setToolTip(text)
            name.setMinimumWidth(30)
            name.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
            stack.addWidget(name)
            choice = combo([*FIELDS, "--"])
            choice.setCurrentIndex(min(index,3))
            choice.setAccessibleName(f"Filename field {index+1}")
            choice.currentIndexChanged.connect(self.apply_tokens)
            self.roles.append(choice)
            stack.addWidget(choice)
            self.token_box.addWidget(part, 1)

    def delimiter(self):
        return " " if self.separator.currentIndex()==3 else self.separator.currentText()

    def resplit(self, *_):
        if not self.updating:
            self.rebuild_tokens()
            self.apply_tokens()

    def apply_tokens(self, *_):
        if not self.base or self.updating:
            return
        self.strategy.button(0).setChecked(True)
        self.set_labels(lambda: parse_names(self.base.images, self.delimiter(),
                                            [c.currentText() for c in self.roles]))

    def from_parent(self):
        if not self.base:
            return
        if not isinstance(self.source, (str, Path)):
            self.strategy.button(0).setChecked(True)
            self.error("Open a folder to use subfolder names.")
            return
        root = Path(self.source)
        root = root if root.is_dir() else root.parent
        self.set_labels(lambda: [((root/name).parent.name, image_stem(name), "")
                                 for name in self.base.images])

    def set_labels(self, compute):
        try:
            rows = compute()
            if len(rows) != self.meta.rowCount() or any((not g or not s) and (not flag or flag[0]) for g,s,*flag in rows):
                raise ValueError("Each image needs a group and subject.")
        except (OSError, ValueError, re.error, csv.Error) as problem:
            self.error(problem)
            return
        self.updating = True
        try:
            for i, (group, subject, section, *include) in enumerate(rows):
                for j, v in enumerate((group, subject, section),1):
                    self.meta.item(i,j).setText(v)
                if include:
                    self.meta.item(i,4).setCheckState(Qt.Checked if include[0] else Qt.Unchecked)
        finally:
            self.updating = False
        self.metadata_changed()

    def regex_dialog(self):
        if not self.base:
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Advanced metadata")
        form = W.QFormLayout(dialog)
        pattern = W.QLineEdit(r"(.+?)_(.+?)(?:_(.+?))?\..+")
        form.addRow("Regular expression", pattern)
        fields = []
        for n, field in enumerate(FIELDS,1):
            value = W.QSpinBox()
            value.setValue(n)
            fields.append(value)
            form.addRow(field+" capture", value)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            self.set_labels(lambda: parse_regex(self.base.images, pattern.text(), [v.value() for v in fields]))

    def import_metadata(self):
        if not self.base:
            return
        path = W.QFileDialog.getOpenFileName(self, "Import metadata", "", "CSV (*.csv)")[0]
        if path:
            self.strategy.button(2).setChecked(True)
            self.set_labels(lambda: read_labels(path, self.base.images))

    def metadata_rows(self):
        for i in range(self.meta.rowCount()):
            yield tuple(self.meta.item(i,j).text() for j in range(4)) + (
                self.meta.item(i,4).checkState()==Qt.Checked,)

    def export_metadata(self):
        path = W.QFileDialog.getSaveFileName(self, "Export metadata", "metadata.csv", "CSV (*.csv)")[0]
        if not path:
            return
        try:
            write_labels(path,self.metadata_rows(),include_use=True)
            self.status.setText("Saved " + path)
        except OSError as problem:
            self.error(problem)

    def apply_bulk(self):
        rows = (range(self.meta.rowCount()) if self.bulk_scope.currentIndex()
                else [i.row() for i in self.meta.selectionModel().selectedRows()])
        column = self.bulk_field.currentIndex()+1
        value = self.bulk_value.text().strip()
        if not rows or (not value and column < 3):
            self.error("Choose rows and enter a value.")
            return
        self.updating = True
        for i in rows:
            self.meta.item(i,column).setText(value)
        self.updating = False
        self.metadata_changed()

    def use_selected(self, state):
        rows = self.meta.selectionModel().selectedRows()
        if not rows:
            self.error("Select one or more rows first.")
            return
        self.updating = True
        for item in rows:
            self.meta.item(item.row(),4).setCheckState(Qt.Checked if state else Qt.Unchecked)
        self.updating = False
        self.metadata_changed()

    def quick_grid(self):
        if not self.base or not self.included_names():
            self.error("Choose at least one source image first.")
            return
        if self.job:
            self.error("Wait for the current step to finish.")
            return
        if self.active_input!=(self.axes.currentText(),self.projection.currentIndex()):
            self.error("Apply the projection or reload the source first.")
            return
        from .chooser import pooled
        images = {name:self.base.images[name] for name in self.included_names()}
        self.debounce.stop()
        self.start(lambda:[pooled(images,j,quick=True).automatic for j in range(len(self.base.ranges))],
                   self.make_grid,"Computing shared limits for the included images…")

    def make_grid(self,ranges):
        from math import ceil, sqrt
        names = self.included_names()
        self.grid_previous = dict(mode=self.mode.currentIndex(),width=self.width_px.value(),
                                  length=self.length.text(),assignments=self.assignments.copy(),
                                  overrides=self.overrides.copy(),
                                  checked=[self.picks.item(i,0).checkState()==Qt.Checked
                                           for i in range(self.picks.rowCount())])
        self.grid_previous["ranges"] = [[self.channels.item(i,j).text() for j in (1,2)]
                                        for i in range(len(ranges))]
        for i,pair in enumerate(ranges):
            for j,v in enumerate(pair,1):
                self.channels.item(i,j).setText(str(v))
        self.grid_groups = {}
        per_row = ceil(sqrt(len(names)))
        for i,name in enumerate(names):
            file,_,series = name.partition("#series=")
            label = f"{i+1:03} {image_stem(file)}"
            if series:
                label += f" — Series {series}"
            self.grid_groups[name] = label
            self.assignments[label] = i//per_row+1
        self.mode.setCurrentIndex(0)
        self.width_px.setValue(180)
        if self.show_bar.isChecked():
            sizes = [self.calibration_pair(n) for n in names]
            if all(sizes) and all(50<=size[0]*self.view_planes[n].shape[2]*.8
                                   for n,size in zip(names,sizes)):
                self.length.setText("50")
        self.changed()
        self.go(3)

    def exit_grid(self):
        state = self.grid_previous
        self.grid_groups = {}
        self.grid_previous = None
        if not state:
            return
        self.mode.setCurrentIndex(state["mode"])
        self.width_px.setValue(state["width"])
        self.length.setText(state["length"])
        self.assignments = state["assignments"]
        self.overrides = state["overrides"]
        for i,pair in enumerate(state.get("ranges",[])):
            for j,text in enumerate(pair,1):
                self.channels.item(i,j).setText(text)
        for i,checked in enumerate(state["checked"]):
            self.picks.item(i,0).setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.changed()
