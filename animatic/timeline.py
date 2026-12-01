from .core import *
from .render import *
C_RULER = QColor(40, 40, 44)
C_CLIP = QColor(62, 66, 74)
C_ACCENT = QColor(74, 144, 226)
C_AUDIO = QColor(88, 70, 130)
C_PLAYHEAD = QColor(235, 70, 70)


class Timeline(QWidget):
    seekRequested = Signal(float)
    resizeStarted = Signal(int)
    resized = Signal(int, float)
    reordered = Signal(int, int)
    zoomWheel = Signal(int)

    def __init__(self, project: Project):
        super().__init__()
        self.project = project
        self.pps = 90.0
        self.playhead = 0.0
        self.sel = -1
        self.mode = None
        self.src = -1
        self.press_x = 0
        self.drop_index = -1
        self.audio_name = ""
        self._thumbs = {}
        self.setMouseTracking(True)
        self.refresh_size()

    # --- геометрия
    def x_of(self, t):
        return PAD + t * self.pps

    def t_of(self, x):
        return max(0.0, (x - PAD) / self.pps)

    def refresh_size(self):
        total = max(self.project.total(), self.project.audio_duration)
        h = RULER_H + TRACK_H + AUDIO_H + 28
        self.setMinimumSize(int(PAD * 2 + total * self.pps + 300), h)
        self.setMaximumHeight(h)
        self.update()

    def snap(self, d):
        fps = max(1, self.project.fps)
        return max(1 / fps, round(d * fps) / fps)

    def hit_clip(self, pos):
        if not (RULER_H <= pos.y() <= RULER_H + TRACK_H + 8):
            return -1, False
        t = 0.0
        for i, p in enumerate(self.project.panels):
            x0, x1 = self.x_of(t), self.x_of(t + p.duration)
            if x0 <= pos.x() <= x1 + 3:
                return i, pos.x() >= x1 - HANDLE
            t += p.duration
        return -1, False

    def thumb(self, img: QImage):
        key = img.cacheKey()
        pm = self._thumbs.get(key)
        if pm is None:
            if len(self._thumbs) > 300:
                self._thumbs.clear()
            pm = QPixmap.fromImage(img.scaledToHeight(TRACK_H - 8, Qt.SmoothTransformation))
            self._thumbs[key] = pm
        return pm

    # --- рисование
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), C_BG)
        p.fillRect(0, 0, self.width(), RULER_H, C_RULER)
        fm = p.fontMetrics()

        # линейка
        step = next((s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300)
                     if s * self.pps >= 70), 600)
        n = int((self.width() - PAD) / self.pps / step) + 2
        for k in range(n):
            t = k * step
            x = int(self.x_of(t))
            p.setPen(QColor(120, 120, 125))
            p.drawLine(x, RULER_H - 12, x, RULER_H)
            p.drawText(x + 4, RULER_H - 10 + fm.ascent() - 4, fmt(t))
            for m in range(1, 4):
                xm = int(self.x_of(t + step * m / 4))
                p.setPen(QColor(80, 80, 85))
                p.drawLine(xm, RULER_H - 5, xm, RULER_H)

        # клипы
        t = 0.0
        top = RULER_H + 4
        for i, c in enumerate(self.project.panels):
            x0, w = self.x_of(t), c.duration * self.pps
            r = QRectF(x0 + 1, top, w - 2, TRACK_H)
            dim = self.mode == "drag" and i == self.src
            p.setOpacity(0.35 if dim else 1.0)
            p.setPen(Qt.NoPen)
            p.setBrush(C_CLIP)
            p.drawRoundedRect(r, 4, 4)
            p.save()
            p.setClipRect(r.adjusted(2, 2, -2, -2))
            if not c.image.isNull():
                p.drawPixmap(int(r.x() + 2), int(r.y() + 4), self.thumb(c.image))
            p.restore()
            if not c.ocr_ok:   # OCR не уверен — оранжевый уголок
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(240, 160, 40))
                p.drawPolygon(QPolygonF([QPointF(r.x(), r.y()), QPointF(r.x() + 18, r.y()),
                                         QPointF(r.x(), r.y() + 18)]))
            # подпись
            strip = QRectF(r.x(), r.bottom() - 18, r.width(), 18)
            p.setBrush(QColor(0, 0, 0, 160))
            p.drawRoundedRect(strip, 4, 4)
            p.setPen(QColor(235, 235, 235))
            p.drawText(strip.adjusted(5, 0, -3, 0), int(Qt.AlignmentFlag.AlignVCenter.value),
                       fm.elidedText(f"{c.label}  {c.duration:.2f}s{clip_tags(c)}", Qt.ElideRight, int(w - 10)))
            # рамка / ручка
            if i == self.sel:
                p.setPen(QPen(C_ACCENT, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r, 4, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 70))
            p.drawRect(QRectF(r.right() - 3, r.y() + 14, 3, r.height() - 28))
            p.setOpacity(1.0)
            t += c.duration

        # индикатор вставки при перетаскивании
        if self.mode == "drag" and self.drop_index >= 0:
            starts = self.project.starts()
            others = [j for j in range(len(starts)) if j != self.src]
            if self.drop_index < len(others):
                xi = self.x_of(starts[others[self.drop_index]])
            else:
                xi = self.x_of(self.project.total())
            p.setPen(QPen(C_ACCENT, 3))
            p.drawLine(QPointF(xi, top - 2), QPointF(xi, top + TRACK_H + 2))

        # аудио
        ay = RULER_H + TRACK_H + 14
        if self.project.audio_path:
            w = max(self.project.audio_duration, 0.1) * self.pps
            r = QRectF(PAD, ay, w, AUDIO_H)
            p.setPen(Qt.NoPen)
            p.setBrush(C_AUDIO)
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QColor(235, 235, 235))
            p.drawText(r.adjusted(6, 0, -4, 0), int(Qt.AlignmentFlag.AlignVCenter.value),
                       fm.elidedText("♪ " + self.audio_name, Qt.ElideRight, int(w - 10)))
        else:
            p.setPen(QColor(90, 90, 95))
            p.drawText(QRectF(PAD, ay, 400, AUDIO_H), int(Qt.AlignmentFlag.AlignVCenter.value),
                       "аудио-дорожка пуста (Файл → Импорт аудио)")

        # плейхед
        x = self.x_of(self.playhead)
        p.setPen(QPen(C_PLAYHEAD, 2))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        p.setPen(Qt.NoPen)
        p.setBrush(C_PLAYHEAD)
        p.drawPolygon(QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 10)]))

    # --- мышь
    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pos = e.position().toPoint()
        if pos.y() < RULER_H:
            self.mode = "scrub"
            self.seekRequested.emit(self.t_of(pos.x()))
            return
        i, edge = self.hit_clip(pos)
        if i < 0:
            return
        if edge:
            self.mode, self.src = "resize", i
            self.resizeStarted.emit(i)
        else:
            self.mode, self.src, self.press_x = "pending", i, pos.x()
            self.seekRequested.emit(self.t_of(pos.x()))

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self.mode == "scrub":
            self.seekRequested.emit(self.t_of(pos.x()))
        elif self.mode == "resize":
            start = self.project.starts()[self.src]
            self.resized.emit(self.src, self.snap(self.t_of(pos.x()) - start))
        elif self.mode == "pending" and abs(pos.x() - self.press_x) > 6:
            self.mode = "drag"
        if self.mode == "drag":
            starts = self.project.starts()
            others = [j for j in range(len(starts)) if j != self.src]
            self.drop_index = sum(
                1 for j in others
                if self.x_of(starts[j] + self.project.panels[j].duration / 2) < pos.x())
            self.update()
        elif self.mode is None:
            _, edge = self.hit_clip(pos)
            self.setCursor(Qt.SizeHorCursor if edge else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self.mode == "drag" and self.drop_index >= 0 and self.drop_index != self.src:
            self.reordered.emit(self.src, self.drop_index)
        self.mode, self.src, self.drop_index = None, -1, -1
        self.update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoomWheel.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            e.ignore()


# ----------------------------------------------------------------------------
# Экспорт видео через ffmpeg
# ----------------------------------------------------------------------------
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

