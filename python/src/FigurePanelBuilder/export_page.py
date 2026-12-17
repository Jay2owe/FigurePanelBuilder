"""Export controls mirror the final step of the Fiji wizard."""
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from threading import Event
from types import SimpleNamespace

from PIL import Image
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QColor

from .chooser import Plot, result_scores
from .wizard_export import export_bundle


def chart_image(result):
    chart = Plot()
    scores = result_scores(result)
    chart.populate(result,SimpleNamespace(scores=scores))
    labels = [f"{channel} · {group}" for channel in scores for group in chart.records.group.unique()]
    width = max(chart.fontMetrics().horizontalAdvance(s) for s in labels)+24
    chart.resize(max(760,min(16000,width*len(labels)+50)),340)
    image = QImage(chart.width(),chart.height()+64,QImage.Format_RGB888)
    image.fill(Qt.white)
    painter = QPainter(image)
    try:
        painter.setPen(QColor("#183047"))
        font = painter.font()
        font.setPixelSize(15)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(12,22,"Section z scores by channel and group")
        font.setPixelSize(13)
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(12,image.height()-10,
                         "Dots show sections. Outlines mark picks. Coloured bars show group means. The dashed line marks zero.")
        from PySide6.QtCore import QPoint
        chart.render(painter,QPoint(0,32))
    finally:
        painter.end()
    return Image.frombytes("RGB",(image.width(),image.height()),bytes(image.bits()),
                           "raw","RGB",image.bytesPerLine(),1)


class ExportPage:
    def build_export(self):
        from .desktop import button, combo, label, row
        box = self.page("Export figure","")
        self.export_form = W.QWidget()
        form = W.QFormLayout(self.export_form)
        form.setContentsMargins(0,0,0,0)
        form.setSpacing(10)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(18)
        self.destination = W.QLineEdit()
        self.destination.textChanged.connect(self.file_summary)
        self.destination.setPlaceholderText("Existing parent folder or new figure folder")
        destination = row(self.destination,button("Browse",self.browse))
        destination.setSpacing(8)
        form.addRow("Output folder",destination)
        self.dpi = self.number(72,2400,300)
        self.dpi.valueChanged.connect(self.file_summary)
        self.scale_box = combo(["1×","2×","3×","4×"])
        self.scale_box.currentIndexChanged.connect(self.file_summary)
        size = row(self.dpi,W.QLabel("dpi"),W.QLabel("Export scale"),self.scale_box)
        size.setSpacing(12)
        size.addWidget(label("Export scale sets pixel dimensions. DPI sets print size."),1)
        form.addRow("Resolution",size)
        self.scale_box.setToolTip("Scale multiplies the pixel dimensions.")
        self.dpi.setToolTip("Resolution controls the printed size.")
        self.inline_build = button("Build figure",self.export)
        self.formats = {}
        for title,choices in [
            ("Formats",[("png","PNG"),("tiff","TIFF"),("svg","SVG")]),
            ("Also write",[("panels","Individual panels"),("records","Quantification, manifest and methods")]),
            ("Entire project",[("all_png","Full-resolution PNGs"),("all_tiff","Channel TIFF stacks")])]:
            line = W.QHBoxLayout()
            line.setSpacing(18)
            for key,caption in choices:
                field = W.QCheckBox(caption)
                field.setChecked(not key.startswith("all_"))
                field.toggled.connect(self.file_summary)
                self.formats[key] = field
                line.addWidget(field)
            if title=="Also write":
                line.addWidget(self.inline_build)
            line.addStretch()
            form.addRow(title,line)
        self.formats["panels"].setToolTip("PNG saves individual panels including merges. TIFF saves one calibrated channel stack per selected image.")
        self.formats["all_png"].setToolTip("Include unselected sections.")
        self.formats["all_tiff"].setToolTip("Include unselected sections. Stacks contain display-adjusted RGB channels.")
        box.addWidget(self.export_form)
        self.progress_bar = W.QProgressBar()
        self.progress_bar.setRange(0,1)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Ready")
        self.cancel_export = button("Cancel export",self.stop_export)
        self.cancel_export.setEnabled(False)
        self.open_output = button("Open folder",self.open_folder_result)
        self.open_output.setEnabled(False)
        self.measurements_only = button("Save measurements only…",self.save_table)
        self.export_progress.connect(self.report_progress)
        self.cancelling = None
        self.build_button = self.next
        self.files = label("")
        self.files.setWordWrap(False)
        self.export_log = W.QPlainTextEdit()
        self.export_log.setAccessibleName("Export log")
        self.export_log.setReadOnly(True)
        self.export_log.setMinimumSize(240,78)
        self.export_log.setMaximumBlockCount(2000)
        self.export_log.hide()
        self.proof = W.QLabel()
        self.proof.setAlignment(Qt.AlignCenter)
        self.proof.setMinimumSize(270,96)
        self.proof.installEventFilter(self)
        self.proof.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        report = W.QVBoxLayout()
        report.addWidget(self.files)
        report.addWidget(self.export_log,1)
        report.addWidget(self.measurements_only,0,Qt.AlignLeft)
        details = W.QHBoxLayout()
        details.addLayout(report,1)
        details.addWidget(self.proof,1)
        self.label_warning = label("Labels shortened to fit. To edit them, return to Layout and choose External labels.")
        self.label_warning.hide()
        box.addWidget(self.label_warning)
        self.bar_warning = W.QPlainTextEdit()
        self.bar_warning.setAccessibleName("Scale bars omitted")
        self.bar_warning.setReadOnly(True)
        self.bar_warning.setFixedHeight(4*self.bar_warning.fontMetrics().lineSpacing()+12)
        self.bar_warning.hide()
        box.addWidget(self.bar_warning)
        box.addLayout(details,1)
        self.progress_bar.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Fixed)
        controls = row(self.progress_bar,self.cancel_export,self.open_output)
        controls.setStretch(0,1)
        box.addLayout(controls)

    def output_report(self,path):
        try:
            files = sorted(p.relative_to(path) for p in path.rglob("*") if p.is_file())
        except OSError as exc:
            self.export_log.setPlainText(f"Saved to {path}\nCould not list files. {exc}")
            return
        lines = [f"Wrote {len(files)} files to {path}"]
        if self.bar_warning.toPlainText():
            lines.extend(self.bar_warning.toPlainText().splitlines())
        project = Path("Supporting files")/"All project images"
        lines.extend(str(p) for p in files if project not in p.parents)
        count = sum(project in p.parents for p in files)
        if count:
            lines.insert(1,f"{count} files in {project.as_posix()}")
        self.export_log.setMaximumBlockCount(0)
        self.export_log.setPlainText("\n".join(lines))

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if obj is getattr(self,"proof",None) and event.type()==QEvent.Resize:
            self.file_summary()
        return super().eventFilter(obj,event)

    def reset_export_report(self):
        # Keep output_path for safe numbering when rebuilding in the same folder.
        if self.cancelling:
            return
        self.export_log.clear()
        self.export_log.hide()
        self.files.show()
        self.open_output.setEnabled(False)
        self.progress_bar.setRange(0,1)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Ready")

    def file_summary(self,*_):
        if self.result is None or self.pages.currentIndex()!=4 or not self.preview.scene().items():
            return
        scale = self.scale_box.currentIndex()+1
        pixmap = self.preview.scene().items()[0].pixmap()
        self.proof.setPixmap(pixmap.scaled(self.proof.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        formats = [f.upper() for f in ("png","tiff","svg") if self.formats[f].isChecked()]
        self.build_button.setEnabled(bool(formats) and not self.cancelling)
        self.inline_build.setEnabled(self.build_button.isEnabled())
        items = [f"{pixmap.width()*scale} × {pixmap.height()*scale} px   ·   "+", ".join(formats),
                 f"{len(self.result.selected)} of {len(self.result.images)} images selected"]
        if isinstance(self.source,Mapping):
            items.append("Editable project · reopen with the same source images")
        self.formats["panels"].setEnabled("PNG" in formats or "TIFF" in formats)
        if self.formats["panels"].isChecked():
            if "PNG" in formats:
                items.append("Individual images by condition" if self.flash_export else "Full-resolution PNG panels")
            if "TIFF" in formats:
                items.append("One channel TIFF stack per selected image")
        no_scores = self.grid_groups or self.result.settings.get("unguided")
        if self.formats["records"].isChecked():
            items.append("Measurements, selection and methods" if no_scores else
                         "Measurements, selection, group scores and methods")
        if any(self.formats[key].isChecked() for key in ("all_png","all_tiff")):
            items.append(f"All {len(self.result.images)} images, including unselected sections")
        self.formats["records"].setText("Manifest, selection and methods" if no_scores else
                                        "Quantification, manifest and methods")
        self.files.setText("\n".join(items) if formats else "Choose at least one figure format.")
        if not self.cancelling and self.sender() in (*self.formats.values(),self.scale_box,self.destination,self.dpi):
            self.reset_export_report()
            self.status.setStyleSheet("")
            self.status.setText("Check the figure and choose where to save it.")

    def stop_export(self):
        if self.cancelling:
            self.cancelling.set()
            self.cancel_export.setEnabled(False)
            self.progress_bar.setFormat("Cancelling…")

    def report_progress(self,message,value,total):
        if self.cancelling is None:
            return
        self.export_log.appendPlainText(message)
        self.progress_bar.setRange(0,total)
        self.progress_bar.setValue(value)
        if not (self.cancelling and self.cancelling.is_set()):
            self.progress_bar.setFormat("%p%   "+message.replace("%","％"))

    def finish_export(self,failed=None):
        self.cancel_button.setEnabled(True)
        self.cancelling = None
        self.cancel_export.setEnabled(False)
        self.export_form.setEnabled(True)
        self.measurements_only.setEnabled(True)
        self.file_summary()
        if failed is not None:
            self.export_log.show()
            self.files.hide()
            self.export_log.appendPlainText(str(failed))
            self.progress_bar.setFormat("Export cancelled" if isinstance(failed,InterruptedError) else "Export stopped")
        else:
            # The final worker signal can arrive after the completion callback.
            self.progress_bar.setValue(self.progress_bar.maximum())
            self.progress_bar.setFormat("Export complete")

    def export(self):
        path = self.destination.text().strip()
        if not path:
            self.error("Choose a new folder for your figure.")
        elif (self.job and not self.job[2] or self.debounce.isActive()) and self.pages.currentIndex()==4:
            self.export_request = path
            self.status.setText("Exporting after the preview finishes…")
        elif self.job or self.result is None:
            self.error("Wait for a valid preview before exporting.")
        else:
            try:
                self.begin_export(Path(path).expanduser())
            except Exception as exc:
                self.finish_export(exc)
                self.error(exc)

    def figure_destination(self,path):
        """Use a new directory verbatim or create a numbered figure inside a root."""
        import re
        if not path.exists():
            return path
        if not path.is_dir():
            raise ValueError("Choose a folder, not an existing file.")
        source = Path(self.source) if isinstance(self.source,(str,Path)) else None
        if source and source.is_file():
            source = source.parent
        name = self.figure_name or (source.name if source else "Figure")
        if self.grid_groups:
            name = name+"_Quick_grid" if source else "Quick_grid"
        name = re.sub(r"[^a-zA-Z0-9.-]+","_",name).lstrip(".")[:140].rstrip(".") or "Figure"
        if Path(name).is_reserved():
            name = "_"+name
        parent = path/"Figure Panels"
        if getattr(self,"output_path",None)==path.resolve():
            parent,name = path.parent,path.name
        if not parent.exists():
            return parent/name
        if not parent.is_dir():
            raise ValueError("Figure Panels is a file. Choose another parent folder.")
        for index in range(1,10000):
            candidate = parent/(name if index==1 else f"{name}_{index}")
            if not candidate.exists() and not candidate.is_symlink():
                break
        else:
            raise ValueError("Choose a different parent folder.")
        answer = W.QMessageBox.question(self,"Build figure",
            f"Write a new figure folder here?\n{candidate}\nExisting figures will be kept.",
            W.QMessageBox.Ok | W.QMessageBox.Cancel,W.QMessageBox.Cancel)
        if answer==W.QMessageBox.Ok:
            return candidate
        self.status.setText("Export cancelled. Choose a new output folder or build again.")
        return None

    def begin_export(self,path):
        choices = {key:box.isChecked() for key,box in self.formats.items()}
        choices["scale"] = self.scale_box.currentIndex()+1
        if not any(choices[key] for key in ("png","tiff","svg")):
            raise ValueError("Choose at least one figure format.")
        path = self.figure_destination(path)
        if path is None:
            return
        calibration = {}
        for name in self.result.images:
            pair = self.calibration_pair(name)
            if pair:
                calibration[name] = pair
        chart = chart_image(self.result) if choices["records"] and not self.grid_groups and not self.result.settings.get("unguided") else None
        project = self.project_state() if isinstance(self.source,Mapping) else None
        self.cancel_button.setEnabled(False)
        self.cancelling = Event()
        self.open_output.setEnabled(False)
        self.cancel_export.setEnabled(True)
        self.export_form.setEnabled(False)
        self.build_button.setEnabled(False)
        self.measurements_only.setEnabled(False)
        self.files.hide()
        self.export_log.clear()
        self.export_log.setMaximumBlockCount(2000)
        self.export_log.show()
        self.report_progress("Preparing figure",0,1)
        colours = []
        for index in self.channel_indexes:
            palette = self.channels.cellWidget(index,5).currentText()
            colours.append(self.channels.cellWidget(index,3).property("rgb") if palette=="Custom" else palette.upper())
        origins = {name:"user-entered" if self.calibration.get(name) or self.pixel.text().strip()
                   else "image-metadata" for name in calibration}
        sources = dict(colours=colours,calibration=origins)
        work = partial(export_bundle,path,self.result,self.options,choices,calibration,
                       chart,self.cancelling,self.export_progress.emit,sources,self.source,project=project,metadata_rows=list(self.metadata_rows()))
        self.start(work,self.saved,"Writing figure…")
        self.pages.setEnabled(True)
