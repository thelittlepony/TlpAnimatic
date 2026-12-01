from .core import *
from .render import *
from .timeline import *
from .export import *
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project()
        self.undo_stack, self.redo_stack = [], []
        self.modified = False
        self._edit_pushed = False
        self._loading = False
        self.sel = -1
        self.time = 0.0
        self.playing = False
        self.clock = QElapsedTimer()
        self.t0 = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(15)
        self.timer.timeout.connect(self.tick)

        self.player = None  # создаётся лениво при загрузке аудио
        self.muted = False
        self.setAcceptDrops(True)

        self.build_ui()
        self.build_menus()
        self.resize(1280, 820)
        self.new_project(confirm=False)

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        st = self.style()
        self.preview = Preview(self.project)

        # инспектор
        box = QWidget()
        lay = QVBoxLayout(box)
        form = QFormLayout()
        self.e_label = QLineEdit()
        self.s_dur = QDoubleSpinBox()
        self.s_dur.setRange(0.01, 3600)
        self.s_dur.setDecimals(3)
        self.s_dur.setSingleStep(0.1)
        self.s_dur.setSuffix(" с")
        self.s_frames = QSpinBox()
        self.s_frames.setRange(1, 10_000_000)
        self.s_frames.setSuffix(" кадр.")
        self.e_dialog = QPlainTextEdit()
        self.e_action = QPlainTextEdit()
        for e in (self.e_dialog, self.e_action):
            e.setFixedHeight(70)
        self.e_scene = QLineEdit()
        self.e_pnl = QLineEdit()
        self.e_scene.setPlaceholderText("сцена")
        self.e_pnl.setPlaceholderText("панель")
        self.btn_ocr = QPushButton("OCR")
        self.btn_ocr.setToolTip("Распознать сцену и панель из шапки листа заново")
        ids = QHBoxLayout()
        ids.addWidget(self.e_scene)
        ids.addWidget(self.e_pnl)
        ids.addWidget(self.btn_ocr)
        form.addRow("Сцена / панель", ids)
        form.addRow("Название", self.e_label)
        form.addRow("Длительность", self.s_dur)
        form.addRow("", self.s_frames)
        form.addRow("Dialog", self.e_dialog)
        form.addRow("Action", self.e_action)
        lay.addLayout(form)

        cam = QGroupBox("Камера (зум / панорама)")
        cg = QGridLayout(cam)
        cg.addWidget(QLabel("Старт"), 0, 1)
        cg.addWidget(QLabel("Конец"), 0, 2)
        self.cam_spins = {}
        rows = (("Зум", "cam_z{}", 1.0, 8.0, 0.05, "×", 1),
                ("Центр X", "cam_x{}", 0, 100, 1, " %", 100),
                ("Центр Y", "cam_y{}", 0, 100, 1, " %", 100))
        for r, (title, pat, lo, hi, step, suf, sc) in enumerate(rows, 1):
            cg.addWidget(QLabel(title), r, 0)
            for col, k in ((1, "0"), (2, "1")):
                sp = QDoubleSpinBox()
                sp.setRange(lo, hi)
                sp.setSingleStep(step)
                sp.setSuffix(suf)
                sp.setDecimals(2 if sc == 1 else 0)
                sp.valueChanged.connect(self.on_cam)
                cg.addWidget(sp, r, col)
                self.cam_spins[pat.format(k)] = (sp, sc)
        self.chk_ease = QCheckBox("Плавный старт / финиш (ease)")
        self.chk_ease.toggled.connect(self.on_cam)
        cg.addWidget(self.chk_ease, 4, 0, 1, 3)
        presets = QHBoxLayout()
        for text, z0, z1 in (("Сброс", 1.0, 1.0), ("Зум-ин", 1.0, 1.15), ("Зум-аут", 1.15, 1.0)):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _=False, a=z0, b=z1: self.cam_preset(a, b))
            presets.addWidget(btn)
        cg.addLayout(presets, 5, 0, 1, 3)
        lay.addWidget(cam)

        trg = QGroupBox("Переход в эту панель")
        tf = QFormLayout(trg)
        self.cmb_trans = QComboBox()
        self.cmb_trans.addItems(["Склейка", "Наплыв", "Из чёрного"])
        self.s_trans = QDoubleSpinBox()
        self.s_trans.setRange(0.05, 30)
        self.s_trans.setSingleStep(0.1)
        self.s_trans.setSuffix(" с")
        self.cmb_trans.currentIndexChanged.connect(self.on_trans)
        self.s_trans.valueChanged.connect(self.on_trans)
        tf.addRow("Тип", self.cmb_trans)
        tf.addRow("Длительность", self.s_trans)
        lay.addWidget(trg)

        refs = QGroupBox("С листа раскадровки")
        rl = QVBoxLayout(refs)
        self.ref_labels = {}
        for key, title in (("head", "Sc. / Pnl."), ("dialog", "Dialog"), ("action", "Action"), ("timing", "Timing")):
            cap = QLabel(title)
            cap.setStyleSheet("color: gray;")
            img = QLabel()
            img.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            rl.addWidget(cap)
            rl.addWidget(img)
            self.ref_labels[key] = (cap, img)
        lay.addWidget(refs)
        lay.addStretch(1)
        self.inspector = QScrollArea()
        self.inspector.setWidget(box)
        self.inspector.setWidgetResizable(True)
        self.inspector.setFrameShape(QScrollArea.NoFrame)
        self.inspector.setMinimumWidth(420)

        self.e_label.textEdited.connect(self.on_label)
        self.e_scene.textEdited.connect(self.on_ids)
        self.e_pnl.textEdited.connect(self.on_ids)
        self.btn_ocr.clicked.connect(self.rerun_ocr)
        self.s_dur.valueChanged.connect(lambda v: self.set_duration(v))
        self.s_frames.valueChanged.connect(lambda v: self.set_duration(v / self.project.fps))
        self.e_dialog.textChanged.connect(self.on_dialog)
        self.e_action.textChanged.connect(self.on_action)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(self.preview)
        top.addWidget(self.inspector)
        top.setStretchFactor(0, 1)
        top.setStretchFactor(1, 0)
        top.setSizes([600, 460])
        top.splitterMoved.connect(lambda *_: self.update_refs())

        # транспорт
        def tbtn(icon, tip, slot):
            b = QToolButton()
            b.setIcon(st.standardIcon(icon))
            b.setToolTip(tip)
            b.clicked.connect(slot)
            return b

        self.btn_play = tbtn(QStyle.StandardPixmap.SP_MediaPlay, "Играть / пауза (Пробел)", self.toggle_play)
        transport = QHBoxLayout()
        transport.addWidget(tbtn(QStyle.StandardPixmap.SP_MediaSkipBackward, "Предыдущая панель (←)",
                                 lambda: self.step_clip(-1)))
        transport.addWidget(self.btn_play)
        transport.addWidget(tbtn(QStyle.StandardPixmap.SP_MediaSkipForward, "Следующая панель (→)",
                                 lambda: self.step_clip(1)))
        self.lbl_time = QLabel()
        self.lbl_time.setMinimumWidth(240)
        transport.addWidget(self.lbl_time)
        self.chk_loop = QCheckBox("Цикл")
        self.chk_subs = QCheckBox("Субтитры")
        self.chk_subs.setChecked(True)
        self.chk_subs.toggled.connect(self.on_subs)
        transport.addWidget(self.chk_loop)
        transport.addWidget(self.chk_subs)
        transport.addStretch(1)
        transport.addWidget(QLabel("FPS"))
        self.s_fps = QSpinBox()
        self.s_fps.setRange(1, 120)
        self.s_fps.setValue(24)
        self.s_fps.valueChanged.connect(self.on_fps)
        transport.addWidget(self.s_fps)
        transport.addWidget(QLabel("Зум"))
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(10, 500)
        self.zoom.setValue(90)
        self.zoom.setFixedWidth(160)
        self.zoom.valueChanged.connect(self.on_zoom)
        transport.addWidget(self.zoom)
        fit = QToolButton()
        fit.setText("По ширине")
        fit.clicked.connect(self.zoom_fit)
        transport.addWidget(fit)

        # таймлайн
        self.timeline = Timeline(self.project)
        self.timeline.seekRequested.connect(self.on_seek)
        self.timeline.resizeStarted.connect(lambda i: self.push_undo())
        self.timeline.resized.connect(self.on_timeline_resize)
        self.timeline.reordered.connect(self.on_reorder)
        self.timeline.zoomWheel.connect(lambda d: self.zoom.setValue(int(self.zoom.value() * (1.15 if d > 0 else 1 / 1.15)) + (1 if d > 0 else -1)))
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.timeline)
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addLayout(transport)
        bl.addWidget(self.scroll)

        main = QSplitter(Qt.Vertical)
        main.addWidget(top)
        main.addWidget(bottom)
        main.setStretchFactor(0, 1)
        main.setStretchFactor(1, 0)
        main.setSizes([370, 350])
        self.setCentralWidget(main)

    def build_menus(self):
        mb = self.menuBar()

        def add(menu, text, slot, shortcut=None, checkable=False, checked=False):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(shortcut)
            if checkable:
                a.setCheckable(True)
                a.setChecked(checked)
            a.triggered.connect(slot)
            menu.addAction(a)
            self.addAction(a)
            return a

        m = mb.addMenu("Файл")
        add(m, "Новый проект", lambda: self.new_project(), QKeySequence.New)
        add(m, "Открыть…", self.open_project, QKeySequence.Open)
        add(m, "Сохранить", self.save_project, QKeySequence.Save)
        add(m, "Сохранить как…", self.save_project_as, QKeySequence("Ctrl+Shift+S"))
        m.addSeparator()
        add(m, "Импорт листов раскадровки…", self.import_sheets, QKeySequence("Ctrl+I"))
        self.act_ocr = add(m, "Распознавать сцену и панель (OCR) при импорте", lambda: None,
                           checkable=True, checked=True)
        self.act_skip_blank = add(m, "Пропускать пустые панели при импорте", lambda: None,
                                  checkable=True, checked=True)
        add(m, "Импорт изображений как кадров…", self.import_images)
        add(m, "Импорт аудио…", self.import_audio)
        add(m, "Убрать аудио", self.remove_audio)
        m.addSeparator()
        add(m, "Экспорт видео (ffmpeg)…", self.export_video, QKeySequence("Ctrl+E"))
        add(m, "Экспорт PNG-последовательности…", self.export_png)
        add(m, "Экспорт таймшита (CSV)…", self.export_csv)
        self.act_burn = add(m, "Вшивать реплики (Dialog) в видео", lambda: None, checkable=True)
        m.addSeparator()
        add(m, "Выход", self.close, QKeySequence.Quit)

        m = mb.addMenu("Правка")
        add(m, "Отменить", self.do_undo, QKeySequence.Undo)
        add(m, "Повторить", self.do_redo, QKeySequence.Redo)
        m.addSeparator()
        add(m, "Дублировать панель", self.op_duplicate, QKeySequence("Ctrl+D"))
        add(m, "Разрезать панель на плейхеде", self.op_split, QKeySequence("Ctrl+B"))
        add(m, "Удалить панель", self.op_delete, QKeySequence.Delete)
        add(m, "Сдвинуть влево", lambda: self.op_move(-1), QKeySequence("Alt+Left"))
        add(m, "Сдвинуть вправо", lambda: self.op_move(1), QKeySequence("Alt+Right"))
        add(m, "Добавить пустую панель", self.op_add_blank)
        add(m, "Заменить изображение…", self.op_replace_image)
        add(m, "Длительность всех панелей…", self.op_set_all_duration)

        m = mb.addMenu("Воспроизведение")
        add(m, "Играть / пауза", self.toggle_play, QKeySequence(Qt.Key_Space))
        add(m, "Следующая панель", lambda: self.step_clip(1), QKeySequence(Qt.Key_Right))
        add(m, "Предыдущая панель", lambda: self.step_clip(-1), QKeySequence(Qt.Key_Left))
        add(m, "Кадр вперёд", lambda: self.step_frame(1), QKeySequence("Shift+Right"))
        add(m, "Кадр назад", lambda: self.step_frame(-1), QKeySequence("Shift+Left"))
        add(m, "В начало", lambda: self.on_seek(0), QKeySequence(Qt.Key_Home))
        self.act_mute = add(m, "Выключить звук", self.on_mute, checkable=True)

        m = mb.addMenu("Вид")
        add(m, "Приблизить", lambda: self.zoom.setValue(int(self.zoom.value() * 1.25) + 1), QKeySequence("Ctrl+="))
        add(m, "Отдалить", lambda: self.zoom.setValue(int(self.zoom.value() / 1.25)), QKeySequence("Ctrl+-"))
        add(m, "Таймлайн по ширине", self.zoom_fit, QKeySequence("Ctrl+0"))
        add(m, "Безопасная зона", self.on_safe, checkable=True)

    # ------------------------------------------------------------ undo/redo
    def snapshot(self):
        return [copy.copy(p) for p in self.project.panels], self.project.fps

    def restore(self, snap):
        self.project.panels = [copy.copy(p) for p in snap[0]]
        self.project.fps = snap[1]
        self.s_fps.blockSignals(True)
        self.s_fps.setValue(self.project.fps)
        self.s_fps.blockSignals(False)

    def push_undo(self):
        self.undo_stack.append(self.snapshot())
        del self.undo_stack[:-100]
        self.redo_stack.clear()
        self._edit_pushed = False
        self.set_modified(True)

    def push_undo_once(self):
        if not self._edit_pushed:
            self.push_undo()
            self._edit_pushed = True

    def do_undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.snapshot())
            self.restore(self.undo_stack.pop())
            self.after_edit(min(self.sel, len(self.project.panels) - 1))

    def do_redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.snapshot())
            self.restore(self.redo_stack.pop())
            self.after_edit(min(self.sel, len(self.project.panels) - 1))

    def set_modified(self, v):
        self.modified = v
        name = os.path.basename(self.project.path) if self.project.path else "Без названия"
        self.setWindowTitle(f"{'*' if v else ''}{name} — {APP_NAME}")

    # --------------------------------------------------------------- выбор
    def after_edit(self, new_sel):
        """Вызывается после структурных правок: пересчитать всё и встать на клип."""
        self.timeline.refresh_size()
        n = len(self.project.panels)
        new_sel = max(0, min(new_sel, n - 1)) if n else -1
        self.sel = -2  # форсировать перезагрузку инспектора
        t = self.project.starts()[new_sel] if new_sel >= 0 else 0.0
        self.set_time(t)

    def select(self, idx):
        self.sel = idx
        self.timeline.sel = idx
        self._edit_pushed = False
        self.load_inspector(idx)

    def load_inspector(self, idx):
        self._loading = True
        ok = 0 <= idx < len(self.project.panels)
        self.inspector.widget().setEnabled(ok)
        if ok:
            p = self.project.panels[idx]
            self.e_label.setText(p.label)
            self.e_scene.setText(p.scene)
            self.e_pnl.setText(p.pnl)
            self.s_dur.setValue(p.duration)
            self.s_frames.setValue(max(1, round(p.duration * self.project.fps)))
            self.e_dialog.setPlainText(p.dialog)
            self.e_action.setPlainText(p.action)
            for attr, (sp, sc) in self.cam_spins.items():
                sp.setValue(getattr(p, attr) * sc)
            self.chk_ease.setChecked(p.ease)
            self.cmb_trans.setCurrentIndex(TRANS.index(p.transition) if p.transition in TRANS else 0)
            self.s_trans.setValue(p.trans_dur)
            self.update_refs()
        else:
            self.e_label.clear()
            self.e_scene.clear()
            self.e_pnl.clear()
            self.e_dialog.clear()
            self.e_action.clear()
            for cap, lab in self.ref_labels.values():
                cap.hide()
                lab.hide()
        self._loading = False

    def cur(self):
        return self.project.panels[self.sel] if 0 <= self.sel < len(self.project.panels) else None

    # -------------------------------------------------- изменения из инспектора
    def on_label(self, text):
        if self.cur() and not self._loading:
            self.push_undo_once()
            self.cur().label = text
            self.timeline.update()

    def on_ids(self, *_):
        c = self.cur()
        if c and not self._loading:
            self.push_undo_once()
            c.scene, c.pnl = self.e_scene.text().strip(), self.e_pnl.text().strip()
            c.label = make_label(c.scene, c.pnl)
            c.ocr_ok = True
            self._loading = True
            self.e_label.setText(c.label)
            self._loading = False
            self.timeline.update()

    def ocr_hint(self):
        QMessageBox.information(
            self, APP_NAME,
            "OCR не найден. Установите один из движков:\n\n"
            "  pip install rapidocr-onnxruntime\n"
            "или pytesseract + tesseract-ocr (системный пакет).\n\n"
            "Пока сцена и панель можно вводить вручную.")

    def rerun_ocr(self):
        c = self.cur()
        if not c:
            return
        if not ocr_engine():
            self.ocr_hint()
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            sc, pn = detect_ids(c.head_img)
        finally:
            QApplication.restoreOverrideCursor()
        self.push_undo()
        if sc:
            c.scene = sc
        if pn:
            c.pnl = pn
        c.label = make_label(c.scene, c.pnl, bool(sc and pn))
        c.ocr_ok = bool(sc and pn)
        self.load_inspector(self.sel)
        self.timeline.update()
        self.statusBar().showMessage(f"OCR: сцена «{sc or '—'}», панель «{pn or '—'}»", 5000)

    def on_dialog(self):
        if self.cur() and not self._loading:
            self.push_undo_once()
            self.cur().dialog = self.e_dialog.toPlainText()
            self.update_preview()

    def on_action(self):
        if self.cur() and not self._loading:
            self.push_undo_once()
            self.cur().action = self.e_action.toPlainText()

    def update_refs(self):
        """Оригиналы с листа: масштабируем по ширине инспектора, высота не сжимается."""
        p = self.cur()
        if not p:
            return
        wpx = max(300, self.inspector.viewport().width() - 60)
        for key, (cap, lab) in self.ref_labels.items():
            img = getattr(p, key + "_img")
            has = not img.isNull()
            cap.setVisible(has)
            lab.setVisible(has)
            if has:
                pm = QPixmap.fromImage(img).scaledToWidth(wpx, Qt.SmoothTransformation)
                lab.setPixmap(pm)
                lab.setFixedSize(pm.size())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.update_refs()

    def on_cam(self, *_):
        c = self.cur()
        if not c or self._loading:
            return
        self.push_undo_once()
        for attr, (sp, sc) in self.cam_spins.items():
            setattr(c, attr, sp.value() / sc)
        c.ease = self.chk_ease.isChecked()
        self.update_preview()
        self.timeline.update()

    def cam_preset(self, z0, z1):
        c = self.cur()
        if c:
            self.push_undo()
            c.cam_z0, c.cam_z1 = z0, z1
            c.cam_x0 = c.cam_x1 = c.cam_y0 = c.cam_y1 = 0.5
            self.load_inspector(self.sel)
            self.update_preview()
            self.timeline.update()

    def on_trans(self, *_):
        c = self.cur()
        if not c or self._loading:
            return
        self.push_undo_once()
        c.transition = TRANS[self.cmb_trans.currentIndex()]
        c.trans_dur = self.s_trans.value()
        self.update_preview()
        self.timeline.update()

    def on_safe(self, v=False):
        self.preview.show_safe = v
        self.preview.update()

    def on_mute(self, v=False):
        self.muted = v
        if self.player:
            self.aout.setMuted(v)

    def set_duration(self, d):
        c = self.cur()
        if not c or self._loading:
            return
        self.push_undo_once()
        c.duration = max(0.01, d)
        self._loading = True
        self.s_dur.setValue(c.duration)
        self.s_frames.setValue(max(1, round(c.duration * self.project.fps)))
        self._loading = False
        self.timeline.refresh_size()
        self.time = self.project.starts()[self.sel]
        self.timeline.playhead = self.time
        self.update_time_label()

    def on_timeline_resize(self, i, d):
        self.project.panels[i].duration = d
        self.set_modified(True)
        self.timeline.refresh_size()
        if i == self.sel:
            self._loading = True
            self.s_dur.setValue(d)
            self.s_frames.setValue(max(1, round(d * self.project.fps)))
            self._loading = False
        self.update_time_label()

    def on_reorder(self, src, dst):
        self.push_undo()
        p = self.project.panels.pop(src)
        self.project.panels.insert(dst, p)
        self.after_edit(dst)

    def on_fps(self, v):
        self.project.fps = v
        self.set_modified(True)
        if self.cur():
            self.load_inspector(self.sel)
        self.update_time_label()

    def on_subs(self, v):
        self.preview.show_subtitles = v
        self.preview.update()

    # ------------------------------------------------------------- время
    def update_preview(self):
        self.preview.set_time(self.time)

    def update_time_label(self):
        fps = self.project.fps
        self.lbl_time.setText(f"{fmt(self.time)} / {fmt(self.project.total())}   "
                              f"кадр {int(self.time * fps + 1e-6)}")

    def set_time(self, t, follow=False):
        t = max(0.0, min(t, self.project.total()))
        self.time = t
        idx = self.project.index_at(t) if self.project.panels else -1
        if idx != self.sel:
            self.select(idx)
        self.timeline.playhead = t
        self.timeline.update()
        self.update_preview()
        self.update_time_label()
        if follow:
            self.scroll.ensureVisible(int(self.timeline.x_of(t)), 10, 120, 10)

    def on_seek(self, t):
        self.set_time(t)
        if self.playing:
            self.t0 = self.time
            self.clock.restart()
            if self.player:
                self.player.setPosition(int(self.time * 1000))

    def step_clip(self, d):
        if not self.project.panels:
            return
        i = self.project.index_at(self.time)
        starts = self.project.starts()
        if d < 0 and self.time - starts[i] > 0.05:
            target = i  # сперва в начало текущей
        else:
            target = max(0, min(len(starts) - 1, i + d))
        self.on_seek(starts[target])

    def step_frame(self, d):
        self.on_seek(self.time + d / self.project.fps)

    # ------------------------------------------------------------- плеер
    def toggle_play(self):
        if self.playing:
            self.pause()
        elif self.project.panels:
            if self.time >= self.project.total() - 1e-6:
                self.set_time(0)
            self.playing = True
            self.t0 = self.time
            self.clock.start()
            self.timer.start()
            self.btn_play.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
            if self.player and self.project.audio_path:
                self.player.setPosition(int(self.time * 1000))
                self.player.play()

    def pause(self):
        self.playing = False
        self.timer.stop()
        self.btn_play.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        if self.player:
            self.player.pause()

    def tick(self):
        t = self.t0 + self.clock.elapsed() / 1000.0
        total = self.project.total()
        if t >= total:
            if self.chk_loop.isChecked():
                self.set_time(0)
                self.t0 = 0.0
                self.clock.restart()
                if self.player and self.project.audio_path:
                    self.player.setPosition(0)
                return
            self.pause()
            self.set_time(total)
            return
        self.set_time(t, follow=True)

    # -------------------------------------------------------------- зум
    def on_zoom(self, v):
        self.timeline.pps = float(v)
        self.timeline.refresh_size()
        self.scroll.ensureVisible(int(self.timeline.x_of(self.time)), 10, 200, 10)

    def zoom_fit(self):
        total = max(self.project.total(), 1.0)
        w = self.scroll.viewport().width() - 2 * PAD - 20
        self.zoom.setValue(max(10, min(500, int(w / total))))

    # ---------------------------------------------------------- операции
    def op_duplicate(self):
        if self.cur():
            self.push_undo()
            self.project.panels.insert(self.sel + 1, copy.copy(self.cur()))
            self.after_edit(self.sel + 1)

    def op_delete(self):
        if self.cur():
            self.push_undo()
            i = self.sel
            del self.project.panels[i]
            self.after_edit(i)

    def op_split(self):
        c = self.cur()
        if not c:
            return
        fps = self.project.fps
        local = round((self.time - self.project.starts()[self.sel]) * fps) / fps
        if local < 1 / fps - 1e-9 or c.duration - local < 1 / fps - 1e-9:
            self.statusBar().showMessage("Поставьте плейхед внутрь панели, чтобы разрезать", 4000)
            return
        self.push_undo()
        z, x, y = cam_state(c, local / c.duration)
        b = copy.copy(c)
        b.duration = c.duration - local
        b.label = c.label + "b"
        b.transition = "cut"
        b.cam_z0, b.cam_x0, b.cam_y0 = z, x, y
        if cam_moves(c):
            c.ease = b.ease = False
        c.duration = local
        c.cam_z1, c.cam_x1, c.cam_y1 = z, x, y
        self.project.panels.insert(self.sel + 1, b)
        self.after_edit(self.sel + 1)

    def op_move(self, d):
        i, j = self.sel, self.sel + d
        if self.cur() and 0 <= j < len(self.project.panels):
            self.push_undo()
            ps = self.project.panels
            ps[i], ps[j] = ps[j], ps[i]
            self.after_edit(j)

    def op_add_blank(self):
        img = QImage(1280, 720, QImage.Format.Format_RGB32)
        img.fill(Qt.white)
        self.push_undo()
        i = self.sel + 1 if self.cur() else len(self.project.panels)
        self.project.panels.insert(i, Panel(image=img, label="new"))
        self.after_edit(i)

    def op_replace_image(self):
        if not self.cur():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Заменить изображение", "", IMAGE_FILTER)
        if path:
            img = QImage(path)
            if not img.isNull():
                self.push_undo()
                self.cur().image = img
                self.after_edit(self.sel)

    def op_set_all_duration(self):
        if not self.project.panels:
            return
        v, ok = QInputDialog.getDouble(self, "Длительность", "Секунд на панель:", DEFAULT_DURATION,
                                       0.04, 600, 2)
        if ok:
            self.push_undo()
            for p in self.project.panels:
                p.duration = v
            self.after_edit(self.sel)

    # ------------------------------------------------------------ импорт
    def import_sheets(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Импорт листов раскадровки", "", IMAGE_FILTER)
        if files:
            self.import_sheet_files(files)

    def import_sheet_files(self, files):
        files = sorted(files, key=natural_key)
        use_ocr = self.act_ocr.isChecked()
        if use_ocr and not ocr_engine():
            self.ocr_hint()
            use_ocr = False
        self.push_undo()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        added, skipped, bad = 0, 0, 0
        first_new = len(self.project.panels)
        sheet_no = 1 + len({p.label[:-1] for p in self.project.panels if p.label[:-1].isdigit()})
        for f in files:
            img = QImage(f)
            if img.isNull():
                bad += 1
                continue
            last = self.project.panels[-1].scene if self.project.panels and self.project.panels[-1].scene else "1"
            panels, sk = slice_sheet(img, sheet_no, self.act_skip_blank.isChecked(),
                                     ocr=use_ocr, last_scene=last)
            self.project.panels.extend(panels)
            added += len(panels)
            skipped += sk
            sheet_no += 1
        QApplication.restoreOverrideCursor()
        unsure = sum(1 for q in self.project.panels[first_new:] if not q.ocr_ok)
        self.after_edit(first_new if added else self.sel)
        self.zoom_fit()
        self.statusBar().showMessage(
            f"Импортировано панелей: {added}, пустых пропущено: {skipped}"
            + (f", OCR не уверен в {unsure} (оранжевый уголок на клипе — проверьте / нажмите OCR)"
               if use_ocr and unsure else "")
            + (f", не открылось файлов: {bad}" if bad else ""), 8000)

    def import_images(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Импорт изображений", "", IMAGE_FILTER)
        if not files:
            return
        files.sort(key=natural_key)
        self.push_undo()
        first = len(self.project.panels)
        for f in files:
            img = QImage(f)
            if not img.isNull():
                self.project.panels.append(Panel(image=img, label=os.path.splitext(os.path.basename(f))[0]))
        self.after_edit(first)

    def import_audio(self):
        if not HAS_AUDIO:
            QMessageBox.warning(self, APP_NAME, "QtMultimedia недоступен.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Импорт аудио", "",
                                              "Аудио (*.wav *.mp3 *.ogg *.flac *.m4a *.aac);;Все файлы (*)")
        if path:
            self.set_audio(path)
            self.set_modified(True)

    def ensure_player(self):
        if self.player is None and HAS_AUDIO:
            self.player = QMediaPlayer()
            self.aout = QAudioOutput()
            self.player.setAudioOutput(self.aout)
            self.aout.setMuted(self.muted)
            self.player.durationChanged.connect(self.on_audio_duration)
        return self.player

    def set_audio(self, path):
        self.project.audio_path = path
        self.project.audio_duration = 0.0
        self.timeline.audio_name = os.path.basename(path)
        if self.ensure_player():
            self.player.setSource(QUrl.fromLocalFile(path))
        self.timeline.refresh_size()

    def remove_audio(self):
        self.project.audio_path = ""
        self.project.audio_duration = 0.0
        if self.player:
            self.player.stop()
            self.player.setSource(QUrl())
        self.timeline.refresh_size()
        self.set_modified(True)

    def on_audio_duration(self, ms):
        self.project.audio_duration = ms / 1000.0
        self.timeline.refresh_size()

    # ------------------------------------------------------ сохранение/загрузка
    def confirm_discard(self):
        if not self.modified:
            return True
        r = QMessageBox.question(self, APP_NAME, "Сохранить изменения?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def new_project(self, confirm=True):
        if confirm and not self.confirm_discard():
            return
        self.pause()
        self.project.panels = []
        self.project.path = ""
        self.project.fps = 24
        self.s_fps.setValue(24)
        self.remove_audio()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.after_edit(-1)
        self.set_modified(False)

    def save_project_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить проект", "", f"Animatic (*{PROJECT_EXT})")
        if not path:
            return False
        if not path.endswith(PROJECT_EXT):
            path += PROJECT_EXT
        self.project.path = path
        return self.save_project()

    def save_project(self):
        if not self.project.path:
            return self.save_project_as()
        path = self.project.path
        assets = os.path.splitext(path)[0] + "_assets"
        os.makedirs(assets, exist_ok=True)
        for f in os.listdir(assets):
            if re.fullmatch(r"\d{4}_(draw|head|dialog|action|timing)\.png", f):
                os.remove(os.path.join(assets, f))
        rel = os.path.basename(assets)
        data = {"version": 1, "fps": self.project.fps, "audio": self.project.audio_path, "panels": []}
        for i, p in enumerate(self.project.panels):
            d = {"label": p.label, "duration": p.duration, "dialog": p.dialog, "action": p.action}
            d.update({k: getattr(p, k) for k in CAM_KEYS})
            for key in ("draw", "head", "dialog", "action", "timing"):
                img = p.image if key == "draw" else getattr(p, key + "_img")
                if not img.isNull():
                    name = f"{i:04d}_{key}.png"
                    img.save(os.path.join(assets, name))
                    d[key + "_file"] = f"{rel}/{name}"
            data["panels"].append(d)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        self.set_modified(False)
        self.statusBar().showMessage("Сохранено: " + path, 4000)
        return True

    def open_project(self, path=None):
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Открыть проект", "", f"Animatic (*{PROJECT_EXT})")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            base = os.path.dirname(path)
            panels = []
            for d in data["panels"]:
                def load(key):
                    f = d.get(key + "_file")
                    return QImage(os.path.join(base, f)) if f else QImage()
                panels.append(Panel(image=load("draw"), duration=d["duration"], label=d["label"],
                                    dialog=d.get("dialog", ""), action=d.get("action", ""),
                                    dialog_img=load("dialog"), action_img=load("action"),
                                    timing_img=load("timing"), head_img=load("head"),
                                    **{k: d[k] for k in CAM_KEYS if k in d}))
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Не удалось открыть проект:\n{e}")
            return
        self.pause()
        self.project.panels = panels
        self.project.path = path
        self.project.fps = data.get("fps", 24)
        self.s_fps.blockSignals(True)
        self.s_fps.setValue(self.project.fps)
        self.s_fps.blockSignals(False)
        audio = data.get("audio", "")
        if audio and os.path.exists(audio):
            self.set_audio(audio)
        else:
            self.remove_audio()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.after_edit(0)
        self.zoom_fit()
        self.set_modified(False)

    # ------------------------------------------------------------ экспорт
    def ask_resolution(self, items):
        res, ok = QInputDialog.getItem(self, "Экспорт", "Разрешение:", items, 0, False)
        return tuple(map(int, res.split("x"))) if ok else None

    def render_for_export(self, n, w, h):
        t = n / self.project.fps + 1e-6
        img = compose(self.project, t, w, h)
        if self.act_burn.isChecked():
            c = self.project.panels[self.project.index_at(t)]
            p = QPainter(img)
            draw_subtitle(p, QRect(0, 0, w, h), c.dialog)
            p.end()
        return img

    def export_video(self):
        if not self.project.panels:
            return
        ff = find_ffmpeg(self)
        if not ff:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт видео", "animatic.mp4",
                                              "MP4 (*.mp4);;MOV (*.mov);;WebM (*.webm)")
        if not path:
            return
        size = self.ask_resolution(["1280x720", "1920x1080", "854x480", "3840x2160"])
        if not size:
            return
        w, h = size
        fps = self.project.fps
        total = max(1, round(self.project.total() * fps))
        audio = self.project.audio_path if self.project.audio_path and os.path.exists(self.project.audio_path) else ""
        enc = ffmpeg_encoders(ff)
        webm = path.lower().endswith(".webm")

        cmd = [ff, "-y", "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "bgra", "-video_size", f"{w}x{h}",
               "-framerate", str(fps), "-i", "pipe:0"]
        if audio:
            cmd += ["-i", audio, "-map", "0:v", "-map", "1:a"]
        if webm:
            cmd += ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "32", "-deadline", "realtime", "-cpu-used", "5"]
        elif "libx264" in enc or not enc:
            cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast"]
        else:   # сборка ffmpeg без x264
            cmd += ["-c:v", "mpeg4", "-q:v", "2"]
        cmd += ["-pix_fmt", "yuv420p", "-r", str(fps)]
        if not webm:
            cmd += ["-movflags", "+faststart"]
        if audio:
            cmd += ["-c:a", "libopus" if webm else "aac", "-af", "apad", "-shortest"]
        cmd.append(os.path.abspath(path))

        snap = copy.copy(self.project)
        snap.panels = [copy.copy(p) for p in self.project.panels]
        worker = ExportWorker(cmd, snap, w, h, total, self.act_burn.isChecked())
        prog = QProgressDialog("Рендер видео…", "Отмена", 0, total, self)
        prog.setWindowTitle(APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setAutoClose(False)
        prog.setAutoReset(False)
        prog.setMinimumDuration(0)
        prog.canceled.connect(worker.cancel)
        worker.progress.connect(prog.setValue)

        def done(ok, msg):
            prog.canceled.disconnect()
            prog.close()
            worker.wait()
            if ok:
                self.statusBar().showMessage("Экспортировано: " + path, 8000)
            elif msg == "__cancel__":
                if os.path.exists(path):
                    os.remove(path)
                self.statusBar().showMessage("Экспорт отменён", 4000)
            else:
                QMessageBox.critical(self, "ffmpeg", msg)

        worker.result.connect(done)
        self._worker = worker
        prog.show()
        worker.start()

    def export_png(self):
        if not self.project.panels:
            return
        d = QFileDialog.getExistingDirectory(self, "Папка для PNG-последовательности")
        if not d:
            return
        size = self.ask_resolution(["1280x720", "1920x1080", "854x480"])
        if not size:
            return
        w, h = size
        total = max(1, round(self.project.total() * self.project.fps))
        prog = QProgressDialog("Рендер кадров…", "Отмена", 0, total, self)
        prog.setWindowTitle(APP_NAME)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        n = 0
        for n in range(total):
            self.render_for_export(n, w, h).save(os.path.join(d, f"frame_{n:05d}.png"))
            if n % 3 == 0:
                prog.setValue(n)
                QApplication.processEvents()
                if prog.wasCanceled():
                    break
        prog.close()
        self.statusBar().showMessage(f"Экспортировано кадров: {n + 1}", 6000)

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт таймшита", "timesheet.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            wr = csv.writer(fh)
            wr.writerow(["#", "panel", "start_sec", "duration_sec", "start_frame", "frames", "dialog", "action"])
            fps, t = self.project.fps, 0.0
            for i, p in enumerate(self.project.panels, 1):
                wr.writerow([i, p.label, f"{t:.3f}", f"{p.duration:.3f}", round(t * fps),
                             round(p.duration * fps), p.dialog, p.action])
                t += p.duration

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        low = [f.lower() for f in files]
        proj = [f for f in files if f.endswith(PROJECT_EXT)]
        audio = [f for f in files if f.lower().endswith((".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"))]
        imgs = [f for f, l in zip(files, low) if l.endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"))]
        if proj:
            self.open_project(proj[0])
            return
        if audio:
            self.set_audio(audio[0])
            self.set_modified(True)
        if imgs:
            self.import_sheet_files(imgs)

    def closeEvent(self, e):
        if self.confirm_discard():
            self.pause()
            e.accept()
        else:
            e.ignore()


# ----------------------------------------------------------------------------

