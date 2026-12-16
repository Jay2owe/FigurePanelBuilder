"""Export controls mirror the final step of the Fiji wizard."""
from functools import partial
from math import isfinite
from pathlib import Path
from threading import Event
from types import SimpleNamespace

from PIL import Image
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QColor

from .chooser import Plot, z_scores
from .wizard_export import export_bundle


def chart_image(result):
    chart = Plot()
    scores = z_scores(result.measurements)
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
                         "Each dot is a section. Outlined dots are selected. Horizontal lines show group means.")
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
        self.destination.setPlaceholderText("New output folder")
        destination = row(self.destination,button("Browse",self.browse))
        destination.setSpacing(8)
        form.addRow("Output folder",destination)
        self.dpi = self.number(36,2400,300)
        self.scale_box = combo(["1×","2×","3×","4×"])
        self.scale_box.currentIndexChanged.connect(self.file_summary)
        size = row(self.dpi,W.QLabel("dpi"),W.QLabel("Export scale"),self.scale_box)
        size.setSpacing(12)
        size.addStretch()
        form.addRow("Resolution",size)
        form.addRow("",label("Scale changes pixel dimensions. Resolution controls printed size."))
        self.formats = {}
        for title,choices in [
            ("Formats",[("png","PNG"),("tiff","TIFF"),("svg","SVG"),("panels","Individual panels")]),
            ("Also write",[("records","Quantification, manifest and methods")]),
            ("Entire project",[("all_png","Full-resolution PNGs"),("all_tiff","Channel TIFF stacks")])]:
            line = W.QHBoxLayout()
            line.setSpacing(18)
            for key,caption in choices:
                field = W.QCheckBox(caption)
                field.setChecked(not key.startswith("all_"))
                field.toggled.connect(self.file_summary)
                self.formats[key] = field
                line.addWidget(field)
            line.addStretch()
            form.addRow(title,line)
        form.addRow("",label("Entire project includes unselected sections. Stacks contain display-adjusted RGB channels."))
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
        actions = row(self.cancel_export,self.open_output)
        actions.addStretch()
        actions.addWidget(self.measurements_only)
        box.addLayout(actions)
        box.addWidget(self.progress_bar)
        self.files = label("")
        self.proof = W.QLabel()
        self.proof.setAlignment(Qt.AlignCenter)
        self.proof.setMinimumSize(270,96)
        self.proof.installEventFilter(self)
        self.proof.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        box.addLayout(row(self.files,self.proof),1)

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if obj is getattr(self,"proof",None) and event.type()==QEvent.Resize:
            self.file_summary()
        return super().eventFilter(obj,event)

    def file_summary(self,*_):
        if self.result is None or self.pages.currentIndex()!=4 or not self.preview.scene().items():
            return
        scale = self.scale_box.currentIndex()+1
        pixmap = self.preview.scene().items()[0].pixmap()
        self.proof.setPixmap(pixmap.scaled(self.proof.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        formats = [f.upper() for f in ("png","tiff","svg") if self.formats[f].isChecked()]
        self.build_button.setEnabled(bool(formats) and not self.cancelling)
        items = [f"{pixmap.width()*scale} × {pixmap.height()*scale} px   ·   "+", ".join(formats),
                 f"{len(self.result.selected)} of {len(self.result.images)} images selected"]
        if self.formats["panels"].isChecked():
            items.append("Full-resolution PNG and TIFF panels")
        if self.formats["records"].isChecked():
            items.append("Measurements, selection, group scores and methods")
        if any(self.formats[key].isChecked() for key in ("all_png","all_tiff")):
            items.append(f"All {len(self.result.images)} included images")
        self.files.setText("\n".join(items) if formats else "Choose at least one figure format.")

    def stop_export(self):
        if self.cancelling:
            self.cancelling.set()
            self.cancel_export.setEnabled(False)
            self.progress_bar.setFormat("Cancelling…")

    def report_progress(self,message,value,total):
        self.progress_bar.setRange(0,total)
        self.progress_bar.setValue(value)
        self.progress_bar.setFormat("%p%   "+message.replace("%","％"))

    def finish_export(self,failed=False):
        self.cancelling = None
        self.cancel_export.setEnabled(False)
        self.export_form.setEnabled(True)
        self.measurements_only.setEnabled(True)
        self.build_button.setEnabled(True)
        if failed:
            self.progress_bar.setFormat("Export stopped")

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
                self.finish_export(True)
                self.error(exc)

    def begin_export(self,path):
        choices = {key:box.isChecked() for key,box in self.formats.items()}
        choices["scale"] = self.scale_box.currentIndex()+1
        if not any(choices[key] for key in ("png","tiff","svg")):
            raise ValueError("Choose at least one figure format.")
        if path.exists():
            raise FileExistsError("Choose a new output folder.")
        calibration = {}
        for name in self.result.images:
            pair = self.calibration.get(name)
            if not pair and self.pixel.text().strip():
                size = float(self.pixel.text())
                if not isfinite(size) or size<=0:
                    raise ValueError("Check the pixel size in Layout.")
                pair = (size,size)
            if pair:
                swap = self.orientations.get(name) in ("rotate-left","rotate-right","transpose","anti-transpose")
                calibration[name] = pair[::-1] if swap else pair
        chart = chart_image(self.result) if choices["records"] else None
        self.cancelling = Event()
        self.open_output.setEnabled(False)
        self.cancel_export.setEnabled(True)
        self.export_form.setEnabled(False)
        self.build_button.setEnabled(False)
        self.measurements_only.setEnabled(False)
        self.report_progress("Preparing figure",0,1)
        work = partial(export_bundle,path,self.result,self.options,choices,calibration,
                       chart,self.cancelling,self.export_progress.emit)
        self.start(work,self.saved,"Writing figure…")
        self.pages.setEnabled(True)
