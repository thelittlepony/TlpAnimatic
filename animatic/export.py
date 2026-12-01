from .core import *
from .render import *


def find_ffmpeg(parent=None):
    """Ищет ffmpeg: сохранённый путь → PATH → просит указать вручную."""
    st = QSettings("tlp", "animatic")
    saved = st.value("ffmpeg_path", "")
    if saved and os.path.isfile(saved):
        return saved
    ff = shutil.which("ffmpeg")
    if ff:
        return ff
    if parent is not None:
        QMessageBox.information(parent, APP_NAME, "ffmpeg не найден в PATH. Укажите путь к ffmpeg.")
        path, _ = QFileDialog.getOpenFileName(parent, "Укажите ffmpeg", "", "ffmpeg (ffmpeg*);;Все файлы (*)")
        if path and os.path.isfile(path):
            st.setValue("ffmpeg_path", path)
            return path
    return ""


def ffmpeg_encoders(ff):
    try:
        r = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True,
                           errors="replace", creationflags=NO_WINDOW, timeout=20)
        return r.stdout
    except Exception:
        return ""


def static_key(project, t):
    """Номер панели, если кадр неподвижен (можно переиспользовать прошлый), иначе None."""
    i = project.index_at(t)
    c = project.panels[i]
    local = t - project.starts()[i]
    tr = min(c.trans_dur, c.duration) if c.transition != "cut" else 0.0
    return None if (cam_moves(c) or local < tr) else i


class ExportWorker(QThread):
    """Рендерит кадры в отдельном потоке и стримит их в ffmpeg (rawvideo через stdin)."""
    progress = Signal(int)
    result = Signal(bool, str)   # ok, сообщение ("__cancel__" при отмене)

    def __init__(self, cmd, project, w, h, total, burn):
        super().__init__()
        self.cmd, self.project, self.w, self.h = cmd, project, w, h
        self.total, self.burn = total, burn
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        err = tempfile.TemporaryFile()
        try:
            proc = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW)
        except Exception as e:
            self.result.emit(False, f"Не удалось запустить ffmpeg:\n{e}")
            return
        fps, last_key, last = self.project.fps, None, b""
        try:
            for n in range(self.total):
                if self._cancel:
                    break
                t = n / fps + 1e-6
                key = static_key(self.project, t)
                if key is None or key != last_key:
                    img = compose(self.project, t, self.w, self.h)
                    if self.burn:
                        c = self.project.panels[self.project.index_at(t)]
                        qp = QPainter(img)
                        draw_subtitle(qp, QRect(0, 0, self.w, self.h), c.dialog)
                        qp.end()
                    last, last_key = bytes(img.constBits()), key
                proc.stdin.write(last)
                if n % 4 == 0:
                    self.progress.emit(n)
        except OSError:
            pass            # ffmpeg завершился раньше — причина будет в stderr
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
        if self._cancel:
            proc.kill()
        proc.wait()
        err.seek(0)
        msg = err.read().decode(errors="replace")[-2000:].strip()
        err.close()
        if self._cancel:
            self.result.emit(False, "__cancel__")
        elif proc.returncode:
            self.result.emit(False, msg or f"ffmpeg завершился с кодом {proc.returncode}")
        else:
            self.result.emit(True, "")


# ----------------------------------------------------------------------------
# Главное окно
# ----------------------------------------------------------------------------
