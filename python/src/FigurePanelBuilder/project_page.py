"""Snapshot wizard controls on the UI thread and check source pixels off-thread."""
from collections.abc import Mapping
from functools import partial
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from .projects import fingerprints, read_project, load_project_file, save_project_file

FILTER = "FigurePanelBuilder project (*.fpb.json)"
PROJECTIONS = ("max","mean","sum","first")


class Projects:
    def project_state(self,options=None):
        def checked(item):
            return item.checkState()==Qt.Checked
        names = list(self.base.images)
        metadata = {name:[self.meta.item(i,j).text() for j in (1,2,3)]+[checked(self.meta.item(i,4))]
                    for i,name in enumerate(names)}
        channels = [[self.channels.item(i,j).text() for j in range(3)]+[
            self.channels.cellWidget(i,3).property("rgb"),checked(self.channels.item(i,4))]
            for i in range(self.channels.rowCount())]
        header = self.channels.verticalHeader()
        stat = None
        if self.stat_source.currentIndex()==2:
            stat = self.measurement.copy()
        elif self.stat_source.currentIndex():
            stat = dict(file=str(Path(self.stat_file.text().strip()).resolve()),column=self.stat_column.currentText())
        kind = "demo" if self.source is None else "arrays" if isinstance(self.source,Mapping) else "files"
        return dict(schema="FigurePanelBuilder/1", source_type=kind,flash_export=self.flash_export,
                    rank_fields=self.ranking.currentIndex()==1,
                    source=str(Path(self.source).resolve()) if kind=="files" else "",
                    axes=self.active_input[0],projection=PROJECTIONS[self.active_input[1]],
                    recursive=self.recursive.isChecked(),fingerprints=fingerprints(self.base),
                    embedded=self.base.settings.get("embedded_pixel_sizes_um",{}),
                    metadata=metadata,channels=channels,statistic=stat,figure_name=self.figure_name,unguided=self.unguided,
                    channel_order=[header.logicalIndex(i) for i in range(header.count())],
                    grid_groups=self.grid_groups.copy(),grid_previous=self.grid_previous,
                    mode=self.mode.currentIndex(),manual=[name for i,name in enumerate(names)
                        if checked(self.picks.item(i,0))],overrides=dict(self.overrides),
                    orientations=dict(self.orientations),order=list(self.order),captions=dict(self.captions),
                    options=self.options if options is None else options,show_bar=self.show_bar.isChecked(),
                    assignments=dict(self.assignments),headings=dict(self.headings),
                    calibration=dict(self.calibration),pixel=self.pixel.text(),length=self.length.text(),
                    destination=self.destination.text(),scale=self.scale_box.currentIndex(),
                    formats={key:box.isChecked() for key,box in self.formats.items()},
                    step=self.pages.currentIndex(),group=self.target_group(),inspect=self.inspect.isChecked())

    def save_project(self):
        if self.job or self.debounce.isActive() or self.base is None or self.load_failed:
            self.error("Load the images and wait for updates before saving a project.")
            return
        self.updating = True
        try:
            candidate,options = self.snapshot(validating=2)
        except ValueError as exc:
            self.error(exc)
            return
        finally:
            self.updating = False
        name,kind = W.QFileDialog.getSaveFileName(self,"Save project",self.figure_name or "figure-project",
                                                  FILTER+";;Fiji project (*.fpb.xml)")
        if not name:
            return
        suffix = ".fpb.xml" if kind.startswith("Fiji") else ".fpb.json"
        path = Path(name if name.lower().endswith((".fpb.json",".fpb.xml")) else name+suffix)
        if self.bar_error and path.name.lower().endswith(".fpb.xml"):
            self.error("Correct the scale bar or save the draft as a Python project.")
            return
        if not candidate.selected and path.name.lower().endswith(".fpb.xml"):
            self.error("Save the unfinished manual selection as a Python project. Fiji requires one pick per group.")
            return
        self.start(partial(save_project_file,path,self.project_state(options)),self.project_saved,"Saving project…")

    def project_title(self,name):
        self.project_name = name
        self.setWindowTitle("FigurePanelBuilder"+(" — "+name if name else ""))

    def project_saved(self,path):
        self.discard_draft()
        self.project_title(Path(path).name)
        self.status.setText(f"Project saved in {path}")

    def open_project(self):
        if self.job:
            self.error("Wait for the current step to finish.")
            return
        name = W.QFileDialog.getOpenFileName(self,"Open project","","FigurePanelBuilder projects (*.fpb.json *.fpb.xml)")[0]
        if not name:
            return
        self.open_project_path(name)

    def open_project_path(self,name):
        if self.job:
            self.error("Wait for the current step to finish.")
            return
        try:
            state = read_project(Path(name))
            state["_opened_name"] = Path(name).name
            self.relink_button.hide()
            self.pending_project = None
            source = self.source
            if state["source_type"]=="files":
                source = Path(state["source"])
                if not source.exists():
                    source = self.locate_images(state,source)
                    if source is None:
                        return
            self.check_project(state,source)
        except Exception as exc:
            self.error(exc)

    def locate_images(self,state,source):
        from .sources import FILTER as image_filter, SUFFIXES
        if "fiji" not in state and (source.is_file() or
                not source.exists() and source.suffix.lower() in SUFFIXES):
            path = W.QFileDialog.getOpenFileName(self,"Locate original image","",image_filter)[0]
        else:
            path = W.QFileDialog.getExistingDirectory(self,"Locate original image folder")
        return Path(path) if path else None

    def check_project(self,state,source):
        from copy import deepcopy
        from .projects import StatisticSourceError
        # Loading XML expands its settings in place. Retry from the unmodified
        # snapshot even if validation stopped halfway through the first load.
        candidate = deepcopy(state)
        def read():
            try:
                return load_project_file(candidate,source)
            except (ValueError,OSError) as exc:
                if state["source_type"]!="files" and not isinstance(exc,StatisticSourceError):
                    raise
                return exc
        def checked(loaded):
            if isinstance(loaded,Exception):
                csv = isinstance(loaded,StatisticSourceError)
                self.pending_project = (state,source,csv)
                self.relink_button.setText("Locate original CSV…" if csv else "Locate original images…")
                self.relink_button.show()
                self.error(str(loaded)+" The open project is unchanged.")
                return
            self.pending_project = None
            from .desktop import Window, show_window
            other = Window(defer_load=True)
            try:
                other.setScreen(self.screen())
                other.resize(self.size())
                other.project_title(candidate["_opened_name"])
                other.restore_project(candidate,loaded)
                show_window(other,self)
            except Exception:
                other.close()
                raise
            self.status.setText(f"Opened {candidate['_opened_name']} in another window.")
        self.start(read,checked,"Checking project sources…")

    def relink_project(self):
        if self.job or not self.pending_project:
            return
        state,source,csv = self.pending_project
        if csv:
            path = W.QFileDialog.getOpenFileName(self,"Locate original CSV","","CSV (*.csv)")[0]
            if not path:
                return
            if "fiji" in state:
                state["fiji"]["statisticCsv"] = str(Path(path).resolve())
            else:
                state["statistic"]["file"] = path
        else:
            source = self.locate_images(state,source)
            if source is None:
                return
        self.check_project(state,source)

    def restore_project(self,state,loaded):
        source,result = loaded
        self.updating = True
        try:
            self.axes.setCurrentText(state["axes"])
            self.projection.setCurrentIndex(PROJECTIONS.index(state["projection"]))
            self.recursive.setChecked(state["recursive"])
            self.screening.hide()
            self.active_set = None
            self.loaded(source,False,result,restore=True)
            self.apply_controls(state)
            self.go(state["step"])
        finally:
            self.updating = False
        self.changed()

    def apply_controls(self,state,reset_ranges=False):
        def set_checked(item,on):
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)
        for i,name in enumerate(self.base.images):
            values = state["metadata"][name]
            for j,v in enumerate(values[:3],1):
                self.meta.item(i,j).setText(v)
            set_checked(self.meta.item(i,4),values[3])
            set_checked(self.picks.item(i,0),name in state["manual"])
        self.update_counts()
        header = self.channels.verticalHeader()
        for position,j in enumerate(state["channel_order"]):
            header.moveSection(header.visualIndex(j),position)
            channel = state["channels"][j]
            for k in range(1 if reset_ranges else 3):
                self.channels.item(j,k).setText(channel[k])
            self.color(j,channel[3])
            set_checked(self.channels.item(j,4),channel[4])
        self.update_arrows()
        self.grid_groups = state.get('grid_groups',{})
        self.grid_previous = state.get('grid_previous')
        self.mode.setCurrentIndex(state["mode"])
        for key in ("order","overrides","orientations","captions","assignments","headings","calibration"):
            setattr(self,key,state[key])
        stat = state["statistic"]
        self.flash_export = bool(state.get("flash_export",False))
        self.ranking.setCurrentIndex(int(bool(state.get("rank_fields",False))))
        self.figure_name = Path(state.get("figure_name","")).name
        self.unguided = bool(state.get("unguided",False))
        if stat and "values" in stat:
            self.set_measurement(stat["column"],stat["values"])
        elif stat:
            self.stat_source.setCurrentIndex(1)
            self.stat_file.setText(stat["file"])
            self.stat_column.setCurrentText(stat["column"])
        options = state["options"]
        self.merge.setChecked(options["merge"])
        self.show_bar.setChecked(state.get("show_bar",options["scale_bar_um"] is not None))
        self.pixel.setText(state["pixel"])
        self.length.setText(state["length"])
        self.width_px.setValue(options["panel_width"])
        self.gap.setValue(options["gap"])
        self.dpi.setValue(options["dpi"])
        design = options["design"]
        self.allow_partial_bars = design.get("allow_partial_bars",False)
        self.bar_corner.setCurrentText(design["bar_corner"])
        for key,field in self.fields.items():
            if key not in design:
                continue
            value = design[key]
            if isinstance(field,W.QCheckBox):
                field.setChecked(value)
            elif isinstance(field,W.QSpinBox):
                field.setValue(value)
            elif isinstance(field,W.QComboBox):
                if key=="ink" and field.findText(value)<0:
                    field.addItem(value)
                field.setCurrentText(value)
            else:
                field.setText(value)
        self.free_positions = dict(design.get("free_positions",{}))
        self.label_text = dict(design.get("label_text",{}))
        self.destination.setText(state["destination"])
        self.scale_box.setCurrentIndex(state["scale"])
        for key,value in state["formats"].items():
            self.formats[key].setChecked(value)
        self.inspect.setChecked(state["inspect"])
        groups = list(dict.fromkeys(state["metadata"][name][0].strip() for name in self.included_names()))
        self.setup_groups(groups)
        if state["group"] in groups:
            self.tabs.setCurrentIndex(groups.index(state["group"]))
