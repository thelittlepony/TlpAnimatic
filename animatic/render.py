from .core import *


# ----------------------------------------------------------------------------
# Рендер кадра / субтитры
# ----------------------------------------------------------------------------
TEXT_FLAGS = int(Qt.AlignmentFlag.AlignCenter.value) | int(Qt.TextFlag.TextWordWrap.value)


def draw_subtitle(p: QPainter, rect: QRect, text: str):
    if not text.strip():
        return
    f = p.font()
    f.setPixelSize(max(12, int(rect.height() * 0.05)))
    p.setFont(f)
    br = p.fontMetrics().boundingRect(0, 0, int(rect.width() * 0.8), rect.height(), TEXT_FLAGS, text)
    br.moveCenter(QPoint(rect.center().x(), rect.bottom() - br.height() // 2 - int(rect.height() * 0.05)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 170))
    p.drawRoundedRect(br.adjusted(-10, -4, 10, 4), 6, 6)
    p.setPen(Qt.white)
    p.drawText(br, TEXT_FLAGS, text)


def fit_rect(src: QSize, w: int, h: int) -> QRect:
    s = src.scaled(w, h, Qt.KeepAspectRatio)
    return QRect((w - s.width()) // 2, (h - s.height()) // 2, s.width(), s.height())


def cam_state(c: Panel, u: float):
    u = max(0.0, min(1.0, u))
    if c.ease:
        u = u * u * (3 - 2 * u)
    return (c.cam_z0 + (c.cam_z1 - c.cam_z0) * u,
            c.cam_x0 + (c.cam_x1 - c.cam_x0) * u,
            c.cam_y0 + (c.cam_y1 - c.cam_y0) * u)


def cam_moves(c: Panel):
    return (c.cam_z0, c.cam_x0, c.cam_y0) != (c.cam_z1, c.cam_x1, c.cam_y1)


def clip_tags(c: Panel):
    tags = ""
    if cam_moves(c):
        tags += " ·cam"
    if c.transition == "dissolve":
        tags += " ·mix"
    elif c.transition == "fade":
        tags += " ·fade"
    return tags


def draw_panel(p: QPainter, c: Panel, w: int, h: int, u: float):
    img = c.image
    if img.isNull():
        return
    z, cx, cy = cam_state(c, u)
    z = max(1.0, z)
    iw, ih = img.width(), img.height()
    sw, sh = iw / z, ih / z
    sx = min(max(cx * iw - sw / 2, 0), iw - sw)
    sy = min(max(cy * ih - sh / 2, 0), ih - sh)
    p.drawImage(QRectF(fit_rect(img.size(), w, h)), img, QRectF(sx, sy, sw, sh))


def compose(project: Project, t: float, w: int, h: int) -> QImage:
    """Собирает кадр на момент t (камера + переходы). Используется и превью, и экспортом."""
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(Qt.black)
    if not project.panels:
        return img
    i = project.index_at(t)
    c = project.panels[i]
    local = t - project.starts()[i]
    u = local / c.duration if c.duration > 0 else 1.0
    p = QPainter(img)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    alpha = 1.0
    tr = min(c.trans_dur, c.duration) if c.transition != "cut" else 0.0
    if tr > 0 and local < tr:
        alpha = local / tr
        if c.transition == "dissolve" and i > 0:
            draw_panel(p, project.panels[i - 1], w, h, 1.0)
    p.setOpacity(alpha)
    draw_panel(p, c, w, h, u)
    p.end()
    return img


# ----------------------------------------------------------------------------
# Превью
# ----------------------------------------------------------------------------
class Preview(QWidget):
    def __init__(self, project):
        super().__init__()
        self.project = project
        self.time = 0.0
        self.show_subtitles = True
        self.show_safe = False
        self.setMinimumSize(240, 135)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_time(self, t):
        self.time = t
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(12, 12, 13))
        if not self.project.panels:
            p.setPen(QColor(120, 120, 120))
            p.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter.value),
                       "Нет кадров.\nФайл → Импорт листов раскадровки… (или перетащите файлы в окно)")
            return
        r = fit_rect(QSize(16, 9), self.width(), self.height())
        p.drawImage(r.topLeft(), compose(self.project, self.time, r.width(), r.height()))
        if self.show_safe:
            p.setBrush(Qt.NoBrush)
            for k, col in ((0.9, QColor(255, 220, 80, 170)), (0.8, QColor(255, 120, 80, 170))):
                sw, sh = r.width() * k, r.height() * k
                p.setPen(QPen(col, 1, Qt.DashLine))
                p.drawRect(QRectF(r.center().x() - sw / 2, r.center().y() - sh / 2, sw, sh))
        if self.show_subtitles:
            c = self.project.panels[self.project.index_at(self.time)]
            draw_subtitle(p, r, c.dialog)


# ----------------------------------------------------------------------------
# Таймлайн
# ----------------------------------------------------------------------------
RULER_H, TRACK_H, AUDIO_H, PAD, HANDLE = 26, 96, 34, 12, 7
C_BG = QColor(30, 30, 33)

