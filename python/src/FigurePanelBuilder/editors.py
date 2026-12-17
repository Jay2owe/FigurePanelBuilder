"""Interactive previews for editing layout labels and scale bars."""
from copy import deepcopy
from math import hypot
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen
from .chooser import pixmap


def value(field):
    if isinstance(field,W.QCheckBox):
        return field.isChecked()
    if isinstance(field,W.QSpinBox):
        return field.value()
    if isinstance(field,W.QComboBox):
        return field.currentText()
    return field.text()


def assign(field,v):
    if isinstance(field,W.QCheckBox):
        field.setChecked(v)
    elif isinstance(field,W.QSpinBox):
        field.setValue(v)
    elif isinstance(field,W.QComboBox):
        field.setCurrentText(v)
    else:
        field.setText(v)


class Canvas(W.QWidget):
    def __init__(self,dialog):
        super().__init__()
        self.dialog = dialog
        self.owner = dialog.owner
        self.setMinimumSize(310,280)
        self.image = None
        self.drag = None
        self.selected = None
        self.targets = []
        self.setMouseTracking(True)

    def populate(self,image):
        controls = image.info.get("controls",{})
        if self.dialog.title=="Annotations":
            if "panel" not in controls:
                return
            image = image.crop(controls["panel"])
            self.targets = [(kind, QRectF(*controls[kind])) for kind in ("note","bar") if kind in controls]
        else:
            self.targets = [(key,QRectF(*area)) for key,area in controls.get("labels",[])]
        self.image = pixmap(image)
        if self.selected not in dict(self.targets):
            self.selected = self.targets[0][0] if self.targets else None
        if self.dialog.title=="External labels":
            self.dialog.select_text(self.selected)
        self.update()

    def paintEvent(self,event):
        painter = QPainter(self)
        painter.fillRect(self.rect(),QColor("#292d31"))
        if self.image:
            self.scale = min((self.width()-28)/self.image.width(),(self.height()-28)/self.image.height())
            width,height = self.image.width()*self.scale,self.image.height()*self.scale
            self.origin = QPointF((self.width()-width)/2,(self.height()-height)/2)
            painter.translate(self.origin)
            painter.scale(self.scale,self.scale)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(0,0,self.image)
            for key,area in self.targets:
                chosen = self.selected==key or isinstance(key,str)
                color = QColor("#ffcf40" if chosen else "#82b9ed")
                painter.setPen(QPen(color,1.5/self.scale))
                painter.drawRect(area)
                if chosen:
                    painter.fillRect(self.handle(area),color)
        painter.end()

    def handle(self,area):
        radius = 6/self.scale
        return QRectF(area.right()-radius,area.bottom()-radius,radius*2,radius*2)

    def local(self,event):
        return (event.position()-self.origin)/self.scale

    def mousePressEvent(self,event):
        if not self.image or event.button()!=Qt.LeftButton:
            return
        pos = self.local(event)
        for key,area in reversed(self.targets):
            resize = self.handle(area).contains(pos) and (key==self.selected or isinstance(key,str))
            if resize or area.adjusted(-2,-2,2,2).contains(pos):
                self.selected = key
                if isinstance(key,tuple):
                    self.dialog.select_text(key)
                    field = self.owner.fields[key[0]]
                else:
                    field = self.owner.fields["annotation_size" if key=="note" else "thickness"]
                self.drag = (pos,area,resize,field,field.value(),
                             self.owner.fields["header_gap"].value(),self.owner.fields["label_gap"].value())
                self.update()
                break

    def mouseMoveEvent(self,event):
        if not self.image or not hasattr(self,"origin"):
            return
        pos = self.local(event)
        if not self.drag:
            for key,area in self.targets:
                if self.handle(area).contains(pos):
                    self.setCursor(Qt.SizeFDiagCursor)
                    return
                if area.contains(pos):
                    self.setCursor(Qt.SizeAllCursor)
                    return
            self.unsetCursor()
            return
        start,area,resize,field,size,header_gap,label_gap = self.drag
        delta = pos-start
        key = self.selected
        if resize and isinstance(key,str):
            field.setValue(size+int(round(delta.y()*self.scale)/2))
        elif resize:
            field.setValue(size+int((round(delta.x())+round(delta.y()))/4))
        elif isinstance(key,tuple):
            if key[0]=="channel":
                self.owner.fields["header_gap"].setValue(round(header_gap-delta.y()))
            if key[0]=="subject":
                self.owner.fields["label_gap"].setValue(round(label_gap-delta.x()))
        else:
            x = (area.x()+delta.x())/self.image.width()
            y = (area.y()+delta.y())/self.image.height()
            x,y = min(1,max(0,x)),min(1,max(0,y))
            # Fiji measures distance in fractions of the image dimensions.
            if self.owner.fields["snap"].isChecked() and hypot(min(x,1-x),min(y,1-y)) <= .06:
                corner = ("Top" if y<.5 else "Bottom")+(" left" if x<.5 else " right")
                control = self.owner.fields["note_corner"] if key=="note" else self.owner.bar_corner
                control.setCurrentText(corner)
                x,y = round(x),round(y)
            self.owner.free_positions[key] = (x,y)
            self.owner.changed()

    def mouseReleaseEvent(self,event):
        self.drag = None


class Editor(W.QDialog):
    def __init__(self,owner,title):
        super().__init__(owner)
        self.owner,self.title = owner,title
        self.setWindowTitle("Edit "+title.lower())
        self.setWindowModality(Qt.WindowModal)
        self.outer = W.QVBoxLayout(self)
        self.body = W.QHBoxLayout()
        self.outer.addLayout(self.body,1)
        self.canvas = None
        if title!="Spacing":
            self.canvas = Canvas(self)
            self.body.addWidget(self.canvas,1)
            self.resize(980,620)
        self.form = W.QFormLayout()
        self.body.addLayout(self.form)
        self.form.setSpacing(9)
        self.corner_controls = {}
        if title=="Annotations":
            self.form.addRow(W.QLabel("<b>Label</b>"))
        if title=="External labels":
            self.form.setSpacing(6)
            self.form.addRow(W.QLabel("<b>Selected label</b>"))
            self.text = W.QLineEdit()
            self.kind = W.QLabel("Select a label")
            self.kind.setTextFormat(Qt.PlainText)
            self.kind.setWordWrap(True)
            self.kind.setMaximumWidth(288)
            self.form.addRow(self.kind)
            self.form.addRow("Text",self.text)
            self.text.textEdited.connect(self.change_text)
            original = W.QPushButton("Use original")
            self.reset = original
            original.clicked.connect(self.clear_text)
            self.form.addRow(original)

    def add_slider(self,label,field):
        slider = W.QSlider(Qt.Horizontal)
        slider.setRange(field.minimum(),field.maximum())
        slider.setMinimumWidth(185)
        slider.setValue(field.value())
        slider.valueChanged.connect(field.setValue)
        field.valueChanged.connect(slider.setValue)
        control = W.QHBoxLayout()
        control.addWidget(slider)
        control.addWidget(field)
        self.form.addRow(label,control)

    def complete(self):
        from .desktop import combo
        owner = self.owner
        if self.title=="Spacing":
            self.add_slider("Inner gap",self.mirror_spin(owner.gap))
            self.add_slider("Margin",owner.fields["margin"])
        elif self.title=="Annotations":
            self.form.addRow(W.QLabel("<b>Scale bar</b>"))
            bar = W.QCheckBox("Show scale bar")
            bar.toggled.connect(owner.show_bar.setChecked)
            owner.show_bar.toggled.connect(bar.setChecked)
            bar.setChecked(owner.show_bar.isChecked())
            self.form.addRow(bar)
            lengths = combo([owner.length_menu.itemText(i) for i in range(owner.length_menu.count())])
            lengths.setInsertPolicy(W.QComboBox.NoInsert)
            lengths.setToolTip("Choose a length or type a custom value in micrometres.")
            lengths.setEditable(True)
            lengths.setCurrentText(owner.length.text())
            lengths.currentTextChanged.connect(owner.length.setText)
            owner.length.textChanged.connect(lengths.setCurrentText)
            self.form.addRow("Length (µm)",lengths)
            self.form.addRow("Thickness",owner.fields["thickness"])
            self.form.addRow("Corner",self.corner_control("bar",owner.bar_corner))
            self.form.addRow(W.QLabel("<b>Canvas</b>"))
            snap = owner.fields["snap"]
            snap.setText("Snap dragged objects to corners")
            self.form.addRow(snap)
        else:
            for heading,visibility,size,rotation,distance in [
                    ("Group titles","groups","heading",None,None),
                    ("Column labels","channels","channel","channel_rotation","header_gap"),
                    ("Row labels","subjects","subject","subject_rotation","label_gap")]:
                self.form.addRow(W.QLabel(f"<b>{heading}</b>"))
                control = W.QHBoxLayout()
                control.addWidget(owner.fields[size])
                check = owner.fields[visibility]
                check.setText("Show")
                check.setAccessibleName("Show "+heading.lower())
                control.addWidget(check)
                self.form.addRow("Size (px)",control)
                if rotation:
                    self.form.addRow("Orientation",owner.fields[rotation])
                    self.form.addRow("Distance",owner.fields[distance])
                else:
                    self.form.addRow("Alignment",self.mirror_combo(owner.align))
        self.message = W.QLabel()
        self.message.setWordWrap(True)
        self.outer.addWidget(self.message)
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.outer.addWidget(buttons)
        self.ok = buttons.button(W.QDialogButtonBox.Ok)

    def corner_control(self,key,field):
        copy = W.QComboBox()
        copy.addItems([field.itemText(i) for i in range(field.count())])
        copy.setPlaceholderText("Free position")
        copy.activated.connect(lambda i: self.set_corner(key,field,i))
        self.corner_controls[key] = (copy,field)
        return copy

    def set_corner(self,key,field,index):
        self.owner.free_positions.pop(key,None)
        field.setCurrentIndex(index)
        self.owner.changed()

    def mirror_combo(self,field):
        copy = W.QComboBox()
        copy.addItems([field.itemText(k) for k in range(field.count())])
        copy.setCurrentIndex(field.currentIndex())
        copy.currentIndexChanged.connect(field.setCurrentIndex)
        field.currentIndexChanged.connect(copy.setCurrentIndex)
        return copy

    def mirror_spin(self,field):
        copy = W.QSpinBox()
        copy.setRange(field.minimum(),field.maximum())
        copy.setValue(field.value())
        copy.valueChanged.connect(field.setValue)
        field.valueChanged.connect(copy.setValue)
        return copy

    def showEvent(self,event):
        super().showEvent(event)
        w = self.owner
        self.initial = [(field,value(field)) for field in
                        [*w.fields.values(),w.gap,w.bar_corner,w.show_bar,w.length]]
        self.state = deepcopy((w.free_positions,w.label_text,w.headings,w.captions))
        self.refresh(w.layout_image if hasattr(w,"layout_image") else None)

    def refresh(self,image):
        self.ok.setEnabled(image is not None)
        for key,(copy,field) in self.corner_controls.items():
            position = self.owner.free_positions.get(key)
            free = position and any(v not in (0,1) for v in position)
            copy.setCurrentIndex(-1 if free else field.currentIndex())
        self.message.setText("Adjust spacing across the whole figure." if self.canvas is None else
                             "Drag to move. Drag a yellow handle up or down to resize." if self.title=="Annotations" else
                             "Drag labels to move them. Drag a yellow handle to resize.")
        if self.canvas and image:
            self.canvas.populate(image)

    def select_text(self,key):
        self.reset.setEnabled(bool(key))
        if not key:
            self.kind.setText("Click a label in the preview")
            self.text.clear()
            self.text.setEnabled(False)
            return
        self.text.setEnabled(True)
        kind,name = key
        w = self.owner
        if kind=="heading":
            w.group_name.setCurrentText(name)
            current = w.heading_text.text()
        elif kind=="subject":
            current = w.row_label(name)
        else:
            current = w.label_text.get(name,name)
        title = {"heading":"Group title","subject":"Row label","channel":"Column label"}[kind]
        self.kind.setText(f"{title} · {name}")
        if self.text.text()!=current:
            self.text.setText(current)

    def change_text(self,text):
        if not self.canvas.selected:
            return
        kind,name = self.canvas.selected
        w = self.owner
        if kind=="heading":
            w.heading_text.setText(text)
            w.edit_heading()
        elif kind=="subject":
            w.captions[name] = text or name
        else:
            w.label_text[name] = text
        w.changed()

    def clear_text(self):
        if self.canvas.selected:
            kind,name = self.canvas.selected
            self.change_text(name)
            if kind=="channel":
                self.owner.label_text.pop(name,None)
            self.select_text((kind,name))

    def reject(self):
        w = self.owner
        if hasattr(self,"initial"):
            w.updating = True
            try:
                for field,v in self.initial:
                    assign(field,v)
                w.free_positions,w.label_text,w.headings,w.captions = self.state
                w.show_heading(w.group_name.currentText())
                for i in range(w.rows.rowCount()):
                    w.rows.item(i,1).setText(w.row_label(w.rows.item(i,0).text()))
            finally:
                w.updating = False
            w.changed()
        super().reject()
