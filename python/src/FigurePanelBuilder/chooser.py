"""Native group comparison, range controls and per-section selection."""
from dataclasses import dataclass
from functools import partial
from math import isfinite

import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt, QRectF, Signal, QSize
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QIcon

from .replay import TRANSFORMS

def combine(old, action):
    marker = np.arange(6).reshape(2,3)
    expected = TRANSFORMS[action](TRANSFORMS[old](marker))
    return next(k for k, f in TRANSFORMS.items() if np.array_equal(f(marker), expected))


def sections(data):
    return data.drop_duplicates("image").set_index("image")


def result_scores(result):
    if result.settings.get("unguided"):
        return {}
    scores = z_scores(result.measurements)
    if "guiding_value" in result.measurements:
        return {result.settings["guiding_statistic"]:next(iter(scores.values()))}
    return scores


def z_scores(data):
    field = "guiding_value" if "guiding_value" in data else "brightest_mean"
    result = {}
    for name, values in data.groupby("channel", sort=False):
        raw = values.set_index("image")[field]
        sd = raw.std(ddof=1)
        result[name] = ((raw-raw.mean())/sd if isfinite(sd) and sd>0 else raw*0).to_dict()
    return result


@dataclass(frozen=True)
class Distribution:
    bins: np.ndarray
    observed: tuple
    automatic: tuple
    domain: tuple
    fitted: np.ndarray | None = None


def pooled(images, j, *, quick=False):
    planes = [a[j] for a in images.values()]
    if all(p.dtype.kind=="u" and p.itemsize<=2 for p in planes):
        counts = np.zeros(65536, dtype=np.int64)
        for plane in planes:
            counts += np.bincount(plane.ravel(), minlength=len(counts))
        total = counts.cumsum()
        lo, hi = np.searchsorted(total, np.ceil(total[-1]*np.array([.001,.999])))
        levels = 65536 if any(p.itemsize==2 for p in planes) else 256
        first,last = np.flatnonzero(counts)[[0,-1]]
        if first==last:
            first = min(first,levels-2)
            last = first+1
        if lo==hi:
            # QuickGrid expands downwards. ChannelRail expands upwards
            # unless the percentile is already at the top of the slider.
            if (quick and lo>0) or lo==last:
                lo -= 1
            else:
                hi += 1
        # Fiji's sliders cover observed intensities, but its histogram covers
        # the detector range. Keep this distinction for 8-bit data too.
        edges = np.arange(97)*levels//96
        bins = np.add.reduceat(counts[:levels],edges[:-1])
        fitted = None
        if first>0 or last<levels-1:
            fitted = np.histogram(np.arange(first,last+1),bins=96,range=(first,last),
                                  weights=counts[first:last+1])[0]
        return Distribution(bins,(float(first),float(last)),(float(lo),float(hi)),
                            (0.,float(levels-1)),fitted)
    low = min(float(p.min()) for p in planes)
    high = max(float(p.max()) for p in planes)
    if low==high:
        low, high = min(low,0.), max(high,1.)
    counts = sum(np.histogram(p,bins=96,range=(low,high))[0] for p in planes)
    flat = np.concatenate([p.ravel() for p in planes])
    lo, hi = np.percentile(flat,[.1,99.9],method="inverted_cdf",overwrite_input=True)
    if lo==hi:
        lo,hi = low,high
    return Distribution(counts,(low,high),(float(lo),float(hi)),(low,high))


def pixmap(image):
    qt = QImage(image.tobytes(), image.width, image.height, image.width*3, QImage.Format_RGB888)
    return QPixmap.fromImage(qt.copy())


@dataclass
class Cards:
    names: list
    panels: dict
    chosen: dict
    histograms: dict
    scores: dict


def prepare(browser, result, options, group, width=320):
    """Worker side only. QPixmap creation belongs on the GUI thread."""
    records = sections(result.measurements)
    names = list(records.index[records.group==group])
    n = len(result.ranges)
    layers = [[j] for j in range(n)]
    if n>1 and options["merge"]:
        layers.append(range(n))
    panels = {name:[browser.tile(result, options, name, indices, width) for indices in layers]
              for name in names}
    chosen = {name:[browser.tile(result,options,name,[j],width) for j in range(n)] +
                   [browser.tile(result,options,name,range(n),width)] for name in result.selected}
    key = tuple(result.images)
    if getattr(browser,"histogram_key",None) != key:
        browser.histograms = {j:pooled(result.images,j) for j in range(n)}
        browser.histogram_key = key
    return Cards(names,panels,chosen,browser.histograms,result_scores(result))


def axis_limit(scores):
    """Use Fiji's shared z-score limits for the chart and each section trace."""
    return 1.12*max(1.,max((abs(z) for c in scores.values() for z in c.values()),default=0.))


class Plot(W.QWidget):
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.points = []
        self.scores = {}
        self.setMinimumHeight(104)
        self.setMouseTracking(True)

    def populate(self, result, cards):
        self.scores = cards.scores
        self.span = axis_limit(self.scores)
        self.records = sections(result.measurements)
        self.selected = result.selected
        self.update()

    def paintEvent(self,event):
        self.points = []
        if not self.scores:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(),QColor('white'))
        h = self.height()
        values = list(self.scores.values())
        span = self.span
        groups = list(dict.fromkeys(self.records.group))
        colors = [QColor(code) for code in ("#0072b2","#d55e00","#009e73","#cc79a7","#e69f00","#56b4e9","#644a9b","#505050")]
        ymid = (h-2)/2
        dy = (h-42)/2-10
        slot = (self.width()-44)/len(values)
        dx = min(92.,slot*.68)/max(1,len(groups)-1)
        ticks = (span,span/2,0,-span/2,-span) if h>=137 else (span,0,-span)
        for tick in ticks:
            y = round(ymid-tick/span*dy)
            p.setPen(QPen(QColor("#65717d"),1.4,Qt.DashLine) if tick==0 else QPen(QColor("#dbe1e8")))
            p.drawLine(36,y,self.width()-4,y)
        p.setPen(QColor("#536271"))
        bottom = round(ymid+dy)
        p.drawLine(36,round(ymid-dy),36,bottom)
        p.drawLine(36,bottom,self.width()-4,bottom)
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        legend_x = 38
        for i,group in enumerate(groups):
            color = colors[i%len(colors)]
            p.setPen(color)
            width = min((self.width()-44)//len(groups),p.fontMetrics().horizontalAdvance(group)+26)
            p.setBrush(color)
            p.drawEllipse(QRectF(legend_x,7,6,6))
            p.drawText(legend_x+10,14,p.fontMetrics().elidedText(group,Qt.ElideRight,max(1,width-14)))
            legend_x += width
        p.setPen(QColor("#50647b"))
        for tick in ticks:
            p.drawText(2,int(ymid-tick/span*dy)+4,f"{tick:.2f}" if tick else "0")
        for c,(label, channel) in enumerate(self.scores.items()):
            p.setPen(QColor("#213d50"))
            text = p.fontMetrics().elidedText(label,Qt.ElideRight,max(1,int(slot)-3))
            p.drawText(QRectF(38+c*slot,h-22,slot,20),Qt.AlignCenter,text)
            for i,group in enumerate(groups):
                x = 38+(c+.5)*slot+(i-(len(groups)-1)/2)*dx
                names = self.records.index[self.records.group==group]
                color = colors[i%len(colors)]
                heights = []
                for k,name in enumerate(names):
                    y = ymid-channel[name]/span*dy
                    heights.append(y)
                    px = x + (0,-3,3,-6,6,-9,9)[k%7]*min(1,dx/24)
                    p.setPen(Qt.NoPen)
                    dot = QColor(color)
                    dot.setAlpha(190)
                    p.setBrush(dot)
                    size = 3.5
                    p.drawEllipse(QRectF(px-size,y-size,size*2,size*2))
                    if name in self.selected:
                        p.setPen(QPen(QColor("#141414"),1.4))
                        p.setBrush(Qt.NoBrush)
                        p.drawEllipse(QRectF(px-5,y-5,10,10))
                    self.points.append((px,y,name,label,channel[name]))
                p.setPen(QPen(color,3))
                bar = min(12,dx*.32)
                p.drawLine(round(x-bar),round(np.mean(heights)),round(x+bar),round(np.mean(heights)))
        p.end()

    def near(self, event):
        xy = event.position()
        if self.points:
            def distance(point):
                return (xy.x()-point[0])**2+(xy.y()-point[1])**2
            closest = min(self.points,key=distance)
            if distance(closest)<55:
                return closest[2:]

    def mouseMoveEvent(self, event):
        point = self.near(event)
        self.setToolTip(f"{point[0]} · {point[1]} · z = {point[2]:.3g}" if point else "")

    def mouseReleaseEvent(self, event):
        point = self.near(event)
        if point and event.button()==Qt.LeftButton:
            self.picked.emit(point[0])


class PickCard(W.QStyledItemDelegate):
    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        group, _, section = index.data().partition("\n")
        rect = option.rect.adjusted(4, 3, -4, -4)
        painter.save()
        painter.setClipRect(rect)
        focused = option.state & (W.QStyle.State_Selected | W.QStyle.State_MouseOver)
        painter.fillRect(rect, QColor("#e7f4f4" if focused else "#f8f9fa"))
        painter.setPen(QColor("#00777c" if focused else "#c4cad0"))
        painter.drawRect(rect.adjusted(0, 0, -1, -1))
        content = rect.adjusted(5, 3, -5, -3)
        painter.setPen(QColor("#213d50"))
        for text, alignment in ((group, Qt.AlignTop | Qt.AlignLeft),
                                (section, Qt.AlignBottom | Qt.AlignHCenter)):
            painter.drawText(content, alignment,
                             option.fontMetrics.elidedText(text, Qt.ElideMiddle, content.width()))
        pad = option.fontMetrics.height()+3
        index.data(Qt.DecorationRole).paint(painter, content.adjusted(0,pad,0,-pad),
                                            Qt.AlignTop | Qt.AlignHCenter)
        painter.restore()


class Picks(W.QListWidget):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(PickCard(self))
        self.setFrameShape(W.QFrame.NoFrame)
        self.setMouseTracking(True)

    def fit(self,count):
        from PySide6.QtCore import QSize
        width = max(90,self.width()-self.verticalScrollBar().sizeHint().width()-6)
        columns = max(1,min(2,count,width//74))
        side = width//columns
        rows = max(1,(count+columns-1)//columns)
        height = max(70+2*self.fontMetrics().height()+20,(self.height()-6)//rows)
        self.setIconSize(QSize(side-18,side-18))
        self.setGridSize(QSize(side,height))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit(self.count())


class ChannelScroll(W.QScrollArea):
    def __init__(self,owner):
        super().__init__()
        self.owner = owner

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self.owner,"pick_view"):
            self.owner.reveal_channel(self.owner.pick_view.currentIndex())


class Histogram(W.QWidget):
    clicked = Signal()

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.clicked.emit()
        else:
            super().mousePressEvent(event)

    def __init__(self,bins):
        super().__init__()
        self.bins = bins
        self.logarithmic = False
        self.bounds = (0.,1.)
        self.setMinimumHeight(43)
        self.setToolTip("Pooled pixel counts across the histogram range. Blue shading marks the display limits.")

    def paintEvent(self,event):
        p = QPainter(self)
        w,h = self.width(),self.height()
        p.fillRect(self.rect(),QColor("white"))
        heights = np.log1p(self.bins) if self.logarithmic else self.bins
        scale = (h-8)/max(max(heights),1)
        for i,count in enumerate(heights):
            if not count:
                continue
            x = i*w//len(self.bins)
            height = max(1,round(scale*count))
            p.fillRect(x,h-4-height,max(1,(i+1)*w//len(self.bins)-x),height,QColor("#465465"))
        lo,hi = [round(v*(w-1)) for v in self.bounds]
        p.fillRect(lo,1,max(1,hi-lo),h-2,QColor(62,155,219,55))
        p.setPen(QColor("#4d97c9"))
        for x in (lo,hi):
            p.drawLine(x,1,x,h-2)
        p.end()


class Rail(W.QFrame):
    def __init__(self, window, index, title, color, distribution):
        super().__init__()
        self.setObjectName("channelCard")
        self.setStyleSheet("QFrame#channelCard { border: 1px solid #c4cad0; background: #f8f9fa; }")
        self.setMaximumHeight(252)
        self.win,self.index = window,index
        self.lower,self.upper = distribution.observed
        self.lo,self.hi = distribution.automatic
        self.domain = distribution.domain
        if self.lo==self.hi:
            self.lo,self.hi = min(0,self.lo),max(1,self.hi)
        box = W.QVBoxLayout(self)
        box.setContentsMargins(5,3,5,3)
        box.setSpacing(2)
        self.title_button = title_button = W.QPushButton(title)
        title_button.setCheckable(True)
        title_button.setStyleSheet("QPushButton:checked { background:#d6efed; border:1px solid #00777c; }")
        title_button.clicked.connect(lambda: window.focus_pick(index))
        title_button.setToolTip("Show this channel for the current picks")
        title_button.setAccessibleName(f"Compare {title} across picks")
        header = W.QHBoxLayout()
        header.addWidget(title_button,1)
        self.distribution = distribution
        self.fit_histogram = W.QCheckBox("Fit")
        self.fit_histogram.setAccessibleName(f"Fit {title} histogram to measured intensities")
        self.fit_histogram.setToolTip("Zoom the histogram to the observed values without changing the contrast.")
        self.fit_histogram.setVisible(distribution.fitted is not None)
        self.fit_histogram.setChecked(distribution.fitted is not None and
                                      self.upper-self.lower < .1*(self.domain[1]-self.domain[0]))
        self.fit_histogram.toggled.connect(self.update_histogram)
        header.addWidget(self.fit_histogram)
        box.addLayout(header)
        swatch = QPixmap(14,14)
        swatch.fill(QColor(color))
        title_button.setIcon(QIcon(swatch))
        self.histogram = Histogram(distribution.bins)
        self.histogram.setCursor(Qt.PointingHandCursor)
        self.histogram.clicked.connect(lambda: window.focus_pick(index))
        box.addWidget(self.histogram,1)
        self.log_counts = W.QCheckBox("Log counts")
        self.log_counts.setToolTip("Expand small bars using log(1 + count). Pixel values and contrast stay unchanged.")
        self.log_counts.setAccessibleName(f"Log counts for {title}")
        self.log_counts.setChecked(bool(max(distribution.bins, default=0) > .8 * sum(distribution.bins)))
        self.histogram.logarithmic = self.log_counts.isChecked()
        self.log_counts.toggled.connect(self.update_histogram)
        box.addWidget(self.log_counts)
        self.precision = int(min(65535,max(1,self.upper-self.lower))) if self.upper.is_integer() and self.lower.is_integer() else 65535
        self.sliders = []
        self.edits = []
        for c, name in enumerate(("Min","Max"),1):
            line = W.QHBoxLayout()
            line.addWidget(W.QLabel(name))
            slider = W.QSlider(Qt.Horizontal)
            slider.setRange(0,self.precision)
            slider.valueChanged.connect(partial(self.slide,c))
            slider.sliderReleased.connect(window.finish_drag)
            self.sliders.append(slider)
            line.addWidget(slider)
            box.addLayout(line)
        line = W.QHBoxLayout()
        for c in (1,2):
            field = W.QLineEdit()
            field.setStyleSheet("QLineEdit { padding: 3px 2px; font-size: 12px; }")
            field.setMinimumWidth(field.fontMetrics().horizontalAdvance("65535")+12)
            field.editingFinished.connect(self.commit)
            self.edits.append(field)
            line.addWidget(field)
        auto = W.QPushButton("Auto")
        auto.setAccessibleName(f"Auto contrast for {title}")
        auto.setToolTip("Set this channel range from the cohort histogram.")
        auto.setStyleSheet("QPushButton { padding: 3px; font-size: 12px; }")
        line.setSpacing(2)
        auto.clicked.connect(lambda: self.set_limits(self.lo,self.hi))
        line.addWidget(auto)
        box.addLayout(line)
        box.setSizeConstraint(W.QLayout.SetMinimumSize)

    def update_histogram(self):
        fit = self.fit_histogram.isChecked()
        left,right = self.distribution.observed if fit else self.domain
        self.histogram.logarithmic = self.log_counts.isChecked()
        self.histogram.bins = self.distribution.fitted if fit else self.distribution.bins
        self.histogram.bounds = tuple(max(0.,min(1.,(v-left)/(right-left))) for v in self.current_bounds)
        self.histogram.setToolTip(f"Histogram from {left:g} to {right:g}. Blue shading marks the display range.")
        self.histogram.update()

    def sync(self, bounds):
        self.current_bounds = tuple(bounds)
        self.update_histogram()
        for slider, edit, value in zip(self.sliders,self.edits,bounds):
            slider.blockSignals(True)
            slider.setValue(round((value-self.lower)/(self.upper-self.lower)*self.precision))
            slider.blockSignals(False)
            if not edit.hasFocus():
                edit.setText(f"{value:.12g}")

    def slide(self, col, value):
        if self.sliders[0].value() >= self.sliders[1].value():
            slider = self.sliders[col-1]
            slider.blockSignals(True)
            slider.setValue(self.sliders[2-col].value() + (-1 if col==1 else 1))
            slider.blockSignals(False)
        self.set_limits(*(self.lower+(self.upper-self.lower)*s.value()/self.precision for s in self.sliders))

    def commit(self):
        try:
            lo,hi = (float(e.text()) for e in self.edits)
            if not isfinite(lo) or not isfinite(hi):
                raise ValueError
        except ValueError:
            for edit,value in zip(self.edits,self.current_bounds):
                edit.setText(f"{value:.12g}")
            self.win.error("Enter numeric limits. Previous limits restored.")
            return
        if (lo,hi)==self.current_bounds:
            return
        lo,hi = (min(self.upper,max(self.lower,v)) for v in (lo,hi))
        if lo>=hi:
            step = (self.upper-self.lower)/self.precision
            lo = min(lo,self.upper-step)
            hi = min(self.upper,lo+step)
        self.set_limits(lo,hi)
        for edit,value in zip(self.edits,(lo,hi)):
            edit.setText(f"{value:.12g}")

    def set_limits(self, lo, hi):
        if not isfinite(lo) or not isfinite(hi) or lo>=hi:
            self.win.error("Enter a low limit below the high limit.")
            return
        self.sync((lo,hi))
        for col, v in enumerate((lo,hi),1):
            self.win.channels.item(self.index,col).setText(f"{v:.12g}")

class SectionGrid(W.QTableWidget):
    """Use the same keyboard navigation as the single-selection list in Fiji."""
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def fit_tiles(self):
        count = self.columnCount()-2
        if count<1:
            return
        width = self.viewport().width()
        spine = 78 if width<600 else 92
        tools = 66
        side = max(96,min(320,(width-spine-tools)//count))
        self.setColumnWidth(0,spine)
        self.setColumnWidth(count+1,tools)
        self.verticalHeader().setDefaultSectionSize(side)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_tiles()

    def keyPressEvent(self, event):
        w = self.owner
        key = event.key()
        if not self.rowCount() or w.shown_group!=w.target_group():
            return super().keyPressEvent(event)
        n = self.rowCount()
        step = max(1,self.viewport().height()//self.rowHeight(0))
        offsets = {Qt.Key_Down:1, Qt.Key_Up:-1, Qt.Key_PageDown:step, Qt.Key_PageUp:-step,
                   Qt.Key_Home:-n, Qt.Key_End:n}
        if key not in offsets and key not in (Qt.Key_Space,Qt.Key_Return,Qt.Key_Enter):
            return super().keyPressEvent(event)
        current = max(0,self.currentRow())
        row = min(n-1,max(0,current+offsets.get(key,0)))
        self.setCurrentCell(row,0)
        self.scrollToItem(self.item(row,0))
        if w.mode.currentIndex()==1 or key not in offsets:
            w.select_field(w.cards.names[row])
        event.accept()


def pick_marker():
    pix = QPixmap(9,9)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#00777c"))
    painter.drawEllipse(1,1,7,7)
    painter.end()
    return QIcon(pix)


class ChoicePage:
    def build_chooser(self):
        from .desktop import button, combo, label, row, table
        box = self.page("", "")
        self.mode = combo(["All images","One per group","Manual"])
        self.mode.currentIndexChanged.connect(self.choice_mode_changed)
        self.suggestions = label("")
        self.ranking = combo(["Rank subjects","Rank fields"])
        self.ranking.setToolTip("Rank fields like FLASH, or average each subject’s fields before ranking.")
        self.ranking.currentIndexChanged.connect(self.choice_mode_changed)
        self.ranking.hide()
        actions = row(self.suggestions, self.ranking, self.mode, button("Use suggestions",self.reset_choices))
        actions.setStretch(0,1)
        box.addLayout(actions)
        self.cards = None
        self.rail_signature = None
        self.focused_pick = None
        self.overrides = {}
        self.orientations = {}
        horizontal = W.QSplitter()
        box.addWidget(horizontal,1)
        scroll = ChannelScroll(self)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(175)
        self.rail_widget = W.QWidget()
        self.rail_box = W.QVBoxLayout(self.rail_widget)
        self.rail_box.setContentsMargins(3,4,3,4)
        self.rail_box.setSizeConstraint(W.QLayout.SetMinimumSize)
        scroll.setWidget(self.rail_widget)
        self.channel_scroll = scroll
        sidebar = W.QWidget()
        left = W.QVBoxLayout(sidebar)
        left.setContentsMargins(0,0,0,0)
        left.setSpacing(2)
        self.visible_group = W.QLabel()
        self.visible_group.setTextFormat(Qt.PlainText)
        self.visible_group.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        self.visible_group.setStyleSheet("font-weight: 600; color: #00696c;")
        left.addWidget(self.visible_group)
        shared = W.QLabel("Channels · all groups")
        shared.setToolTip("The same intensity limits apply to every group. Select a channel to compare the current picks.")
        left.addWidget(shared)
        left.addWidget(scroll,1)
        horizontal.addWidget(sidebar)
        work = W.QWidget()
        centre = W.QVBoxLayout(work)
        centre.setContentsMargins(6,0,0,0)
        centre.setSpacing(3)
        self.plot_label = label("Section-level group comparison (z score)\nDots show sections, coloured bars show group means and the dashed line shows the overall mean.")
        centre.addWidget(self.plot_label)
        self.plot = Plot()
        self.plot.picked.connect(self.select_field)
        self.plot.setMaximumHeight(300)
        centre.addWidget(self.plot,3)
        lower = W.QSplitter()
        centre.addWidget(lower,5)
        main = W.QWidget()
        listing = W.QVBoxLayout(main)
        listing.setContentsMargins(0,0,4,0)
        listing.setSpacing(1)
        self.tabs = W.QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setIconSize(QSize(9,9))
        self.marker = pick_marker()
        self.reset_group_views()
        self.tabs.currentChanged.connect(self.switch_group)
        listing.addWidget(self.tabs)
        self.grid = SectionGrid(self)
        self.grid.verticalHeader().hide()
        self.grid.horizontalHeader().setStyleSheet(
            "QHeaderView::section { padding: 6px 1px; font-size: 12px; }")
        self.grid.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.grid.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.grid.setVerticalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        self.grid.setSelectionMode(W.QAbstractItemView.NoSelection)
        self.grid.cellClicked.connect(self.clicked_cell)
        self.grid.currentCellChanged.connect(self.mark_inspected)
        self.grid.setMinimumWidth(300)
        listing.addWidget(self.grid,1)
        lower.addWidget(main)
        strip = W.QWidget()
        right = W.QVBoxLayout(strip)
        right.setContentsMargins(3,0,0,0)
        self.pick_view = combo(["Merge"])
        right.addWidget(W.QLabel("CURRENT PICKS"))
        self.pick_view.currentIndexChanged.connect(self.show_picks)
        self.pick_view.currentIndexChanged.connect(self.reveal_channel)
        self.current_picks = Picks()
        self.current_picks.setViewMode(W.QListView.IconMode)
        self.current_picks.setResizeMode(W.QListView.Adjust)
        self.current_picks.setMovement(W.QListView.Static)
        self.current_picks.setWordWrap(True)
        self.current_picks.itemClicked.connect(self.visit_pick)
        right.addWidget(self.current_picks,1)
        right.addWidget(self.pick_view)
        self.enlarge = button("Inspect larger…",self.inspect_large)
        self.enlarge.setToolTip("Compare sections without changing your picks")
        right.addWidget(self.enlarge)
        lower.addWidget(strip)
        lower.setSizes([740,280])
        horizontal.addWidget(work)
        horizontal.setSizes([215,1025])
        self.picks = table("File","Group","Brightest 1%")
        self.picks.itemChanged.connect(self.changed)
        self.picks.hide()
        box.addWidget(self.picks)
        measurements = W.QCheckBox("Measurements")
        measurements.toggled.connect(self.picks.setVisible)
        box.addLayout(row(label("Display ranges affect appearance only."),measurements))

    def choice_mode_changed(self, *_):
        if not self.updating:
            self.overrides.clear()
            self.changed()

    def reset_choices(self):
        self.overrides.clear()
        self.reset_group_views()
        self.mode.setCurrentIndex(1)
        self.changed()

    def reset_group_views(self):
        self.group_scroll = {}
        self.shown_group = None
        self.reveal_name = None

    def switch_group(self, *_):
        if self.shown_group is not None:
            self.group_scroll[self.shown_group] = self.grid.verticalScrollBar().value()
        self.shown_group = None
        self.visible_group.setText(self.target_group())
        self.visible_group.setToolTip("")
        if self.job and not self.job[2]:
            self.pending = True
        self.grid.setRowCount(0)
        self.navigate()

    def setup_groups(self, groups):
        if [self.tabs.tabText(i) for i in range(self.tabs.count())] == groups:
            return
        self.reset_group_views()
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for group in groups:
            self.tabs.addTab(group)
        self.tabs.blockSignals(False)

    def target_group(self):
        return self.tabs.tabText(max(0,self.tabs.currentIndex()))

    def inspect_large(self):
        if self.job or self.result is None or not self.cards or not self.cards.names:
            return
        names = list(self.cards.names)
        result, options, browser = self.result, self.options, self.browser
        dialog = self.large_dialog = W.QDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle("Inspect sections · selections stay unchanged")
        dialog.setWindowModality(Qt.WindowModal)
        layout = W.QVBoxLayout(dialog)
        tools = W.QHBoxLayout()
        section, channel = W.QComboBox(), W.QComboBox()
        section.addItems(names)
        section.setCurrentIndex(max(0,self.grid.currentRow()))
        channel.addItems(["Merge",*result.ranges])
        channel.setCurrentIndex(max(0,self.pick_view.currentIndex()))
        tools.addWidget(section,1)
        tools.addWidget(channel)
        layout.addLayout(tools)
        view = W.QGraphicsView()
        scene = W.QGraphicsScene(view)
        view.setScene(scene)
        view.setRenderHint(QPainter.SmoothPixmapTransform)
        layout.addWidget(view)
        def show_tile():
            index = channel.currentIndex()
            layers = [index-1] if index else range(len(result.ranges))
            image = browser.tile(result,options,section.currentText(),layers,1400)
            scene.clear()
            scene.addPixmap(pixmap(image))
            scene.setSceneRect(scene.itemsBoundingRect())
            view.fitInView(scene.sceneRect(),Qt.KeepAspectRatio)
        for control in (section,channel):
            control.currentIndexChanged.connect(show_tile)
        size = self.screen().availableGeometry()
        dialog.resize(min(960,int(size.width()*.85)),min(820,int(size.height()*.85)))
        dialog.show()
        show_tile()

    def clicked_cell(self, row, col):
        if self.cards and 0<=row<len(self.cards.names) and col<self.grid.columnCount()-1:
            self.select_field(self.cards.names[row])

    def select_field(self, name):
        if name not in self.included_names():
            return
        index = list(self.base.images).index(name)
        group = self.meta.item(index,1).text().strip()
        self.reveal_name = name
        self.focus_group(group)
        if self.mode.currentIndex() == 1:
            self.overrides[group] = name
            self.changed()
        else:
            self.preview_clicked(name)

    def focus_group(self, group):
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i)==group:
                self.tabs.setCurrentIndex(i)
                break

    def visit_pick(self, item):
        name = item.data(Qt.UserRole)
        self.reveal_name = name
        self.focus_group(self.meta.item(list(self.base.images).index(name),1).text().strip())
        if self.shown_group==self.target_group() and self.cards and name in self.cards.names:
            self.grid.scrollToItem(self.grid.item(self.cards.names.index(name),0))
            self.reveal_name = None

    def orient(self, name, action):
        old = self.orientations.get(name,"normal")
        self.orientations[name] = combine(old,action) if action!="normal" else action
        self.changed()

    def focus_pick(self, source_index):
        if source_index in self.channel_indexes:
            self.pick_view.setCurrentIndex(self.channel_indexes.index(source_index)+1)
            self.mark_channel()

    def reveal_channel(self, index):
        if index > 0 and index <= len(getattr(self,"rails",[])):
            self.channel_scroll.ensureWidgetVisible(self.rails[index-1],0,2)

    def mark_channel(self):
        for j,rail in enumerate(getattr(self,"rails",[]),1):
            rail.title_button.setChecked(j==self.pick_view.currentIndex())

    def show_picks(self, *_):
        if not self.cards or self.result is None:
            return
        self.mark_channel()
        self.current_picks.clear()
        self.current_picks.fit(len(self.result.selected))
        records = sections(self.result.measurements)
        for name in self.result.selected:
            rec = records.loc[name]
            j = self.pick_view.currentIndex()-1
            image = self.cards.chosen[name][j]
            title = f"{rec.group}\n{rec.subject} {rec.section}"
            item = W.QListWidgetItem(QIcon(pixmap(image)),title.strip())
            item.setToolTip(name)
            item.setData(Qt.UserRole,name)
            self.current_picks.addItem(item)

    def mark_inspected(self, row, column, previous, previous_column):
        for index in {previous, row}:
            if index >= 0:
                cell = self.grid.cellWidget(index, 0)
                if isinstance(cell, SectionCell):
                    cell.inspected = index == row
                    cell.update()

    def populate_choices(self, result, options, cards):
        self.cards = cards
        self.displayed_page = 2
        self.result,self.options = result,options
        self.record_history()
        for widget in (self.plot_label,self.plot,self.suggestions):
            widget.setVisible(not result.settings.get("unguided"))
        self.plot.populate(result,cards)
        records = sections(result.measurements)
        selected_groups = {records.loc[n].group for n in result.selected}
        for i in range(self.tabs.count()):
            picked = self.tabs.tabText(i) in selected_groups
            self.tabs.setTabIcon(i,self.marker if picked else QIcon())
            self.tabs.setTabToolTip(i,"Image selected" if picked else "No image selected")
        suggestions = []
        for group,subjects in self.shortlists.items():
            others = " (next: " + ", ".join(subjects[1:]) + ")" if len(subjects)>1 else ""
            suggestions.append(f"{group} — {subjects[0]}{others}")
        self.ranking.setVisible(self.flash_export and not result.settings.get("unguided"))
        prefix = "Suggested fields   " if result.settings.get("rank_fields") else "Suggested subjects   "
        self.suggestions.setText(prefix + "  ·  ".join(suggestions))
        signature = (tuple(result.images), tuple(result.ranges), tuple(self.channel_indexes),tuple(options['colors']))
        if signature != self.rail_signature:
            self.rail_signature = signature
            while self.rail_box.count():
                item = self.rail_box.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self.rails = []
            for j, title in enumerate(result.ranges):
                rail = Rail(self,self.channel_indexes[j],title,options['colors'][j],cards.histograms[j])
                self.rail_box.addWidget(rail,1)
                self.rails.append(rail)
            self.rail_box.setAlignment(Qt.AlignTop)
            self.pick_view.blockSignals(True)
            self.pick_view.clear()
            self.pick_view.addItems(["Merge",*result.ranges])
            self.pick_view.blockSignals(False)
        for rail,bounds in zip(self.rails,result.ranges.values()):
            rail.sync(bounds)
        self.show_picks()
        self.fill_grid()
        self.status.setStyleSheet("")
        if result.settings.get("colour_copies"):
            self.status.setText("Flattened RGB picture. Values measure display colours only. Use original images for fluorescence measurements.")
        else:
            self.status.setText(f"{len(result.selected)} selected   ·   Click a section to select it. Click a channel name to compare picks.")

    def fill_grid(self):
        from .desktop import button, cell
        grid = self.grid
        records = sections(self.result.measurements)
        group = self.target_group()
        switched = self.shown_group != group
        pos = self.group_scroll.get(group) if switched else grid.verticalScrollBar().value()
        self.shown_group = group
        self.visible_group.setText(str(group))
        self.visible_group.setToolTip(f"{group} · {len(self.cards.names)} images")
        current = grid.currentRow()
        titles = list(self.result.ranges)
        if self.options['merge'] and len(titles)>1:
            titles.append("Merge")
        grid.setUpdatesEnabled(False)
        try:
            grid.clearContents()
            grid.setColumnCount(len(titles)+2)
            headings = ["Section",*titles,"Rotate"]
            grid.setHorizontalHeaderLabels(headings)
            for j,heading in enumerate(headings):
                grid.horizontalHeaderItem(j).setToolTip(heading)
            header = grid.horizontalHeader()
            header.setSectionResizeMode(W.QHeaderView.Stretch)
            header.setMinimumSectionSize(54)
            for col in (0,len(titles)+1):
                header.setSectionResizeMode(col,W.QHeaderView.Fixed)
            grid.fit_tiles()
            grid.setRowCount(len(self.cards.names))
            for row, name in enumerate(self.cards.names):
                rec = records.loc[name]
                selected = name in self.result.selected
                title = f"{rec.subject}\n{rec.section}".strip()
                item = cell(title+("\nSelected" if selected else ""), False)
                item.setToolTip(name+"\n"+"\n".join(f"{key}: {values[name]:.3f} SD" for key,values in self.cards.scores.items()))
                item.setBackground(QColor("#cae8e7" if selected else "#f5f7fa"))
                grid.setItem(row,0,item)
                suggested = name in self.proposals
                if not self.result.settings.get("rank_fields"):
                    suggested = any(records.loc[n].group==rec.group and records.loc[n].subject==rec.subject
                                    for n in self.proposals)
                section = SectionCell(title,name,self.cards,selected,suggested)
                section.manual = selected and (self.mode.currentIndex()==2 or (self.mode.currentIndex()==1 and name in self.overrides.values()))
                grid.setCellWidget(row,0,section)
                for col,image in enumerate(self.cards.panels[name],1):
                    panel = Tile(pixmap(image),selected)
                    grid.setCellWidget(row,col,panel)
                tools = W.QWidget()
                tools.setStyleSheet("QPushButton { padding: 1px; min-width: 0px; min-height: 21px; }")
                controls = W.QGridLayout(tools)
                controls.setAlignment(Qt.AlignCenter)
                controls.setContentsMargins(3,3,3,3)
                controls.setSpacing(2)
                for k,(symbol,action) in enumerate((("L","rotate-left"),("R","rotate-right"),
                                                     ("H","flip-horizontal"),("V","flip-vertical"))):
                    b = button(symbol,partial(self.orient,name,action))
                    b.setIcon(orientation_icon(action))
                    b.setText("")
                    b.setToolTip(action.replace("-"," ").capitalize())
                    b.setAccessibleName(f"{name} {action}")
                    controls.addWidget(b,k//2,k%2)
                controls.addWidget(button("Reset",partial(self.orient,name,"normal")),2,0,1,2)
                grid.setCellWidget(row,len(titles)+1,tools)
            grid.updateGeometries()
            names = self.cards.names
            chosen = next((i for i,n in enumerate(names) if n in self.result.selected),0)
            if self.reveal_name in names:
                current = names.index(self.reveal_name)
            elif switched or current<0 or current>=len(names):
                current = chosen
            if names:
                grid.setCurrentCell(current,0)
                self.mark_inspected(current,0,-1,0)
                grid.verticalScrollBar().setValue(pos or 0)
                if self.reveal_name in names:
                    grid.scrollToItem(grid.item(current,0))
            self.reveal_name = None
        finally:
            grid.setUpdatesEnabled(True)


def orientation_icon(action):
    from PySide6.QtGui import QIcon, QPolygonF
    from PySide6.QtCore import QPointF
    canvas = QPixmap(22,22)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor("#183047"),1.8))
    painter.setBrush(QColor("#183047"))
    painter.translate(11,11)
    if action.startswith("rotate"):
        if action=="rotate-right":
            painter.scale(-1,1)
        painter.drawArc(QRectF(-7,-7,14,14), 130*16, -275*16)
        painter.drawPolygon(QPolygonF([QPointF(-8,-9),QPointF(-8,-3),QPointF(-2,-3)]))
    else:
        if action=="flip-vertical":
            painter.rotate(90)
        painter.drawLine(-8,0,8,0)
        for sign in (1,-1):
            painter.drawLine(sign*5,-4,sign*9,0)
            painter.drawLine(sign*9,0,sign*5,4)
    painter.end()
    return QIcon(canvas)


class Tile(W.QWidget):
    def __init__(self, pixels, selected):
        super().__init__()
        self.image,self.selected = pixels,selected
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(),QColor("#cae8e7" if self.selected else "#f5f7fa"))
        rect = self.rect().adjusted(3,3,-3,-3)
        size = self.image.size().scaled(rect.size(),Qt.KeepAspectRatio)
        rect.setSize(size)
        rect.moveCenter(self.rect().center())
        if self.selected:
            p.fillRect(rect.adjusted(-2,-2,2,2),QColor("#106b70"))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(rect,self.image)
        p.end()


class SectionCell(W.QWidget):
    """A section's channel profile against the other sections in its group."""
    def __init__(self,title,name,cards,selected,suggested):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.title,self.name,self.cards = title,name,cards
        self.selected,self.suggested = selected,suggested
        self.manual = self.inspected = False
        self.span = axis_limit(cards.scores)

    def paintEvent(self,event):
        from PySide6.QtCore import QPointF
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(),QColor("#cae8e7" if self.selected else "#f5f7fa"))
        p.setPen(QColor("#183047"))
        fm = p.fontMetrics()
        for i,line in enumerate(self.title.splitlines()[:2]):
            p.drawText(4,18+18*i,fm.elidedText(line,Qt.ElideMiddle,self.width()-8))
        if self.inspected:
            p.fillRect(0,0,3,self.height(),QColor("#cb6d10"))
        status = "Manual" if self.manual else "Selected" if self.selected else "Suggested" if self.suggested else ""
        p.drawText(4,self.height()-6,fm.elidedText(status,Qt.ElideRight,self.width()-6))
        channels = list(self.cards.scores.values())
        if 0<len(channels)<=8:
            top,bottom = (42 if "\n" in self.title else 25),self.height()-24
            center = (top+bottom)/2
            p.setPen(QColor("#848a90"))
            p.drawLine(7,int(center),self.width()-7,int(center))
            for name in [n for n in self.cards.names if n!=self.name]+[self.name]:
                active = name==self.name
                color = ("#d55e00" if self.selected else "#2683bc" if self.suggested else "#262a2f")
                p.setPen(QPen(QColor(color) if active else QColor(72,76,82,55),2 if active else 1))
                points = []
                for i,score in enumerate(channels):
                    x = self.width()/2 if len(channels)==1 else 10+i*(self.width()-20)/(len(channels)-1)
                    points.append(QPointF(x,center-score[name]/self.span*(bottom-top)/2))
                for a,b in zip(points,points[1:]):
                    p.drawLine(a,b)
                for point in points:
                    p.drawEllipse(point,2,2)
        p.end()
