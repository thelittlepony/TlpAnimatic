#!/usr/bin/env python3
"""
tlp. animatic — сборка аниматика из листов раскадровки (PySide6 / Qt6).

Возможности:
  * импорт листов раскадровки (панели A/B режутся автоматически, пустые пропускаются)
  * OCR шапки листа: распознаёт номер сцены (sc.) и панели (pnl.). Почерк распознаётся
    не идеально, поэтому всё можно поправить в инспекторе. Нужен один из движков:
        pip install rapidocr-onnxruntime        (рекомендуется, только pip)
        или pytesseract + установленный tesseract-ocr
  * таймлайн: перетаскивание клипов, изменение длительности за правый край, зум
  * плеер с синхронным аудио, субтитры из поля Dialog
  * инспектор: название, длительность (сек / кадры), Dialog, Action + оригиналы
    рукописных блоков с листа (Dialog / Action / Timing)
  * камера на каждой панели (зум/панорама start→end, ease), переходы (наплыв, из чёрного)
  * разрез панели на плейхеде, безопасная зона, drag & drop файлов в окно
  * undo / redo, сохранение / загрузка проекта
  * экспорт: видео (нужен ffmpeg), PNG-последовательность, CSV-таймшит

Запуск:  pip install PySide6   →   python animatic_maker.py
"""
import copy
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

from PySide6.QtCore import (QPoint, QPointF, QRect, QRectF, QSettings, QSize, Qt, QElapsedTimer,
                            QThread, QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QColor, QImage, QKeySequence, QPainter, QPalette, QPen,
                           QPixmap, QPolygonF)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressDialog, QPushButton, QScrollArea, QSizePolicy, QSlider,
                               QSpinBox, QSplitter, QStyle, QToolButton, QVBoxLayout, QWidget)

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAS_AUDIO = True
except Exception:  # pragma: no cover
    HAS_AUDIO = False

APP_NAME = "tlp. animatic"
PROJECT_EXT = ".sbanim"
IMAGE_FILTER = "Изображения (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff)"

# ----------------------------------------------------------------------------
# Раскладка листа раскадровки (в координатах эталонного листа 1920x1080).
# Если у вас другой шаблон — поправьте эти прямоугольники (x0, y0, x1, y1).
# Вторая колонка получает смещение COL_OFFSET по X.
# ----------------------------------------------------------------------------
REF_W, REF_H = 1920, 1080
COL_OFFSET = 935
PANEL_LETTERS = "AB"   # только запасные имена, если OCR не распознал панель
SLOTS = {   # x, y, w, h левой колонки (правая смещена на COL_OFFSET)
    "head":   (50, 66, 885, 55),      # шапка: sc. / pnl. (для OCR)
    "draw":   (50, 125, 885, 498),
    "dialog": (50, 641, 885, 128),
    "action": (50, 776, 885, 130),
    "timing": (50, 913, 885, 128),
}
# Где в шапке (внутри "head", опорные пиксели) лежат рукописные значения
SC_REL = (32, 0, 168, 55)
PNL_REL = (255, 0, 245, 55)
OCR_MIN_CONF = 0.4
BLANK_DARK_RATIO = 0.0015   # доля тёмных пикселей, ниже которой панель считается пустой
DEFAULT_DURATION = 2.0


# ----------------------------------------------------------------------------
# Данные
# ----------------------------------------------------------------------------
@dataclass
class Panel:
    image: QImage = field(default_factory=QImage)
    duration: float = DEFAULT_DURATION
    label: str = ""
    dialog: str = ""
    action: str = ""
    dialog_img: QImage = field(default_factory=QImage)
    action_img: QImage = field(default_factory=QImage)
    timing_img: QImage = field(default_factory=QImage)
    cam_z0: float = 1.0
    cam_x0: float = 0.5
    cam_y0: float = 0.5
    cam_z1: float = 1.0
    cam_x1: float = 0.5
    cam_y1: float = 0.5
    ease: bool = True
    transition: str = "cut"      # cut | dissolve | fade
    trans_dur: float = 0.5
    scene: str = ""
    pnl: str = ""
    head_img: QImage = field(default_factory=QImage)
    ocr_ok: bool = True


CAM_KEYS = ["cam_z0", "cam_x0", "cam_y0", "cam_z1", "cam_x1", "cam_y1", "ease", "transition",
            "trans_dur", "scene", "pnl"]
TRANS = ["cut", "dissolve", "fade"]


class Project:
    def __init__(self):
        self.fps = 24
        self.panels: list[Panel] = []
        self.audio_path = ""
        self.audio_duration = 0.0
        self.path = ""

    def total(self):
        return sum(p.duration for p in self.panels)

    def starts(self):
        out, acc = [], 0.0
        for p in self.panels:
            out.append(acc)
            acc += p.duration
        return out

    def index_at(self, t):
        acc = 0.0
        for i, p in enumerate(self.panels):
            acc += p.duration
            if t < acc - 1e-9:
                return i
        return len(self.panels) - 1


def fmt(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def natural_key(s):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", s)]


# ----------------------------------------------------------------------------
# Импорт листов
# ----------------------------------------------------------------------------
def is_blank(img: QImage) -> bool:
    small = img.scaled(160, 90, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small = small.convertToFormat(QImage.Format.Format_Grayscale8)
    data = bytes(small.constBits())
    bpl = small.bytesPerLine()
    dark = 0
    for y in range(small.height()):
        row = data[y * bpl: y * bpl + small.width()]
        dark += sum(1 for b in row if b < 110)
    return dark / (small.width() * small.height()) < BLANK_DARK_RATIO


def make_label(scene, pnl, ok=True):
    """Название панели: 'sc.X pnl.Y'."""
    return f"sc.{scene} pnl.{pnl}"


_ocr = {"name": None, "engine": None}


def ocr_engine():
    """Лениво подбирает движок OCR. Возвращает имя ('rapidocr' / 'rapidocr3' / 'tesseract') или ''."""
    if _ocr["name"] is not None:
        return _ocr["name"]
    _ocr["name"] = ""
    try:
        import numpy  # noqa: F401
    except Exception:
        return ""
    for mod, name in (("rapidocr_onnxruntime", "rapidocr"), ("rapidocr", "rapidocr3")):
        try:
            _ocr["engine"] = __import__(mod, fromlist=["RapidOCR"]).RapidOCR()
            _ocr["name"] = name
            return name
        except Exception:
            pass
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        _ocr["engine"], _ocr["name"] = pytesseract, "tesseract"
    except Exception:
        pass
    return _ocr["name"]


SC_FIX = {"I": "1", "l": "1", "i": "1", "|": "1", "!": "1", "O": "0", "o": "0", "S": "5", "B": "8", "Z": "2"}


PNL_FIX = {"(": "C", "[": "C", "{": "C", "<": "C", "|": "I", "!": "I", "¢": "C"}


def _gray_array(img: QImage):
    import numpy as np
    g = img.convertToFormat(QImage.Format.Format_Grayscale8)
    return np.frombuffer(bytes(g.constBits()), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()]


def _clean(text: str, kind: str) -> str:
    if kind == "sc":
        text = "".join(SC_FIX.get(ch, ch) for ch in text)
        return "".join(ch for ch in text if ch.isdigit())[:3]
    text = "".join(PNL_FIX.get(ch, ch) for ch in text)
    return "".join(ch for ch in text.upper() if ch.isascii() and ch.isalnum())[:4]


def _recognize(arr, name, kind):
    """Все варианты запуска движка на одной подготовленной картинке -> [(текст, уверенность)]."""
    import numpy as np
    out = []
    try:
        if name in ("rapidocr", "rapidocr3"):
            rgb = np.stack([arr] * 3, -1)
            if name == "rapidocr":
                eng = _ocr["engine"]
                res, _ = eng(rgb)
                if res:
                    out.append(("".join(r[1] for r in res), min(float(r[2]) for r in res)))
                try:   # только распознавание, без детектора — лучше для одиночного символа
                    res, _ = eng(rgb, use_det=False, use_cls=False)
                    if res:
                        out.append((res[0][0], float(res[0][1])))
                except Exception:
                    pass
            else:
                o = _ocr["engine"](rgb)
                if o is not None and o.txts:
                    out.append(("".join(o.txts), min(float(x) for x in o.scores)))
        else:
            from PIL import Image
            wl = "0123456789" if kind == "sc" else "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
            for psm, white in ((7, True), (8, True), (10, True), (10, False)):
                cfg = f"--psm {psm}" + (f" -c tessedit_char_whitelist={wl}" if white else "")
                out.append((_ocr["engine"].image_to_string(Image.fromarray(arr), config=cfg), 0.6))
    except Exception:
        pass
    return out


def ocr_field(img: QImage, kind: str):
    """kind: 'sc' — цифры, 'pnl' — буква/цифры. Возвращает (текст, уверенность).
    Символ обрезается по границам, масштабируется до нескольких размеров и распознаётся
    несколькими способами; выбирается вариант с лучшей уверенностью."""
    name = ocr_engine()
    if not name or img.isNull():
        return "", 0.0
    import numpy as np
    a0 = _gray_array(img)
    dark = a0 < 150
    if dark.mean() < 0.003:
        return "", 0.0
    ys, xs = np.where(dark)
    box = QRect(int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))
    glyph = img.copy(box)
    best = ("", 0.0)
    for th in (72, 128):
        k = min(10.0, th / max(1, glyph.height()))
        big = glyph.scaled(max(1, round(glyph.width() * k)), max(1, round(glyph.height() * k)),
                           Qt.KeepAspectRatio, Qt.SmoothTransformation)
        arr = np.where(_gray_array(big) < 150, 0, 255).astype(np.uint8)
        arr = np.pad(arr, 48, constant_values=255)
        for text, conf in _recognize(arr, name, kind):
            text = _clean(text, kind)
            if text and conf > best[1]:
                best = (text, conf)
    return best if best[1] >= OCR_MIN_CONF else ("", best[1])


def detect_ids(head: QImage):
    """По кропу шапки возвращает (сцена, панель); пустая строка — не распознано."""
    if head.isNull():
        return "", ""
    sx, sy = head.width() / SLOTS["head"][2], head.height() / SLOTS["head"][3]

    def sub(r):
        return head.copy(QRect(round(r[0] * sx), round(r[1] * sy), round(r[2] * sx), round(r[3] * sy)))

    return ocr_field(sub(SC_REL), "sc")[0], ocr_field(sub(PNL_REL), "pnl")[0]


def slice_sheet(sheet: QImage, sheet_no: int, skip_blank=True, duration=DEFAULT_DURATION,
                ocr=False, last_scene="1"):
    """Режет лист на панели. Возвращает (список Panel, число пропущенных)."""
    sx, sy = sheet.width() / REF_W, sheet.height() / REF_H
    panels, skipped = [], 0
    for col, letter in enumerate(PANEL_LETTERS):
        def crop(key):
            x, y, w, h = SLOTS[key]
            dx = col * COL_OFFSET
            r = QRect(round((x + dx) * sx), round(y * sy), round(w * sx), round(h * sy))
            return sheet.copy(r)

        draw = crop("draw")
        if skip_blank and is_blank(draw):
            skipped += 1
            continue
        head = crop("head")
        scene, pnl, ok = (last_scene if ocr else str(sheet_no)), letter, True
        if ocr:
            sc, pn = detect_ids(head)
            scene, pnl = sc or scene, pn or pnl
            ok = bool(sc and pn)
            last_scene = scene
        panels.append(Panel(image=draw, duration=duration,
                            label=make_label(scene, pnl, ok),
                            scene=scene, pnl=pnl, head_img=head, ocr_ok=ok,
                            dialog_img=crop("dialog"), action_img=crop("action"),
                            timing_img=crop("timing")))
    return panels, skipped
