#!/usr/bin/env python3
import json
import os
import re
import shutil
import socket
import subprocess
import sys
# Ensure we use the venv's python environment (or Flatpak PyQt6 runtime)
from PyQt6.QtCore import QObject, QThread, QUrl, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDesktopServices, QIcon, QPixmap
from PyQt6.QtWidgets import QApplication, QMainWindow, QFileDialog
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PyQt6.QtWebEngineWidgets import QWebEngineView


SETTINGS_PATH = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
    "notez",
    "settings.json",
)
DATA_PATH = os.path.join(
    os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
    "notez",
    "notes.json",
)
BLINK_CONFIG_DIR = os.path.expanduser("~/.config/blink")
APP_NAME = "Notez"
DESKTOP_FILE_NAME = os.environ.get("FLATPAK_ID") or "notez"


def _load_app_icon():
    """Loads multi-size app icon pixmaps so X11 _NET_WM_ICON is never dropped."""
    icon_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "assets", "notez.png"))
    if not os.path.exists(icon_path):
        return QIcon()
    pixmap = QPixmap(icon_path)
    if pixmap.isNull():
        return QIcon(icon_path)
    icon = QIcon()
    # XCB skips single 1024px icons in _NET_WM_ICON; populate standard desktop sizes too.
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    icon.addPixmap(pixmap)
    return icon


def create_application(argv=None):
    """Creates QApplication with WM_CLASS and desktop ID matching the desktop entry."""
    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS",
        "--disable-background-networking --disable-sync --no-pings --disable-extensions --disable-features=MediaRouter,Translate",
    )
    QApplication.setApplicationName(APP_NAME)
    QApplication.setDesktopFileName(DESKTOP_FILE_NAME)
    args = [APP_NAME, *(sys.argv[1:] if argv is None else argv[1:])]
    qt_app = QApplication(args)
    icon = _load_app_icon()
    if not icon.isNull():
        qt_app.setWindowIcon(icon)
    return qt_app


def _load_settings():
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_settings(data):
    os.makedirs(os.path.dirname(SETTINGS_PATH), exist_ok=True)
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _is_blink_installed():
    return bool(
        shutil.which("blink")
        or os.path.exists(os.path.join(BLINK_CONFIG_DIR, "daemon.sock"))
        or os.path.exists(os.path.join(BLINK_CONFIG_DIR, "faces.enc"))
    )


def _default_downloads_dir():
    downloads = os.path.expanduser("~/Downloads")
    return downloads if os.path.isdir(downloads) else os.path.expanduser("~")


def _safe_filename(name, ext):
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip()) or "Note"
    return cleaned if cleaned.lower().endswith(f".{ext}") else f"{cleaned}.{ext}"


def _show_toast(page, msg, is_error=False):
    page.runJavaScript(f"window.showToast && window.showToast({json.dumps(msg)}, {json.dumps(bool(is_error))});")


def _verify_blink_daemon_sock(target_name):
    """Connects directly to Blink's warm UNIX daemon socket; returns True/False or None if unreachable."""
    sock_path = os.path.join(BLINK_CONFIG_DIR, "daemon.sock")
    if not os.path.exists(sock_path):
        return None
    sock = None
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(1.0)
        sock.connect(sock_path)
        payload = json.dumps({
            "op": "verify",
            "target_name": target_name,
            "target_icon": None,
            "max_attempts": 2,
            "allow_password_fallback": True,
            "require_enrolled": True,
        }) + "\n"
        sock.sendall(payload.encode("utf-8"))
        sock.settimeout(120.0)
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(1024)
            if not chunk:
                break
            buf += chunk
        if not buf:
            return False
        resp = json.loads(buf.decode("utf-8", errors="ignore").strip() or "{}")
        return bool(resp.get("ok", False))
    except OSError:
        return None
    except Exception:
        return None
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass


class BlinkVerifyThread(QThread):
    """Runs Blink Face ID check off the Qt UI thread so the editor stays responsive."""

    finished_verify = pyqtSignal(str, str, bool, str)

    def __init__(self, note_id, mode, target_name, parent=None):
        super().__init__(parent)
        self.note_id = note_id
        self.mode = mode
        self.target_name = target_name

    def run(self):
        sock_res = _verify_blink_daemon_sock(self.target_name)
        if sock_res is not None:
            msg = "" if sock_res else "Blink Face ID verification cancelled or denied."
            self.finished_verify.emit(self.note_id, self.mode, sock_res, msg)
            return

        # Fallback if daemon isn't running: locate Blink's python/root from the `blink` launcher if present.
        blink_bin = shutil.which("blink")
        if blink_bin and os.path.isfile(blink_bin):
            try:
                with open(blink_bin, "r", encoding="utf-8", errors="ignore") as f:
                    launcher_txt = f.read()
                m_py = re.search(r'exec\s+("([^"]+)"|(\S+))\s+.*?\s+("([^"]+main\.py)"|(\S+main\.py))', launcher_txt)
                if m_py:
                    py_exe = m_py.group(2) or m_py.group(3)
                    main_py = m_py.group(5) or m_py.group(6)
                    blink_root = os.path.dirname(os.path.dirname(main_py))
                    code = (
                        "import sys; "
                        "from blink.main import _verify_cli_biometric; "
                        "sys.exit(0 if _verify_cli_biometric(sys.argv[1], max_attempts=2) else 1)"
                    )
                    res = subprocess.run(
                        [py_exe, "-c", code, self.target_name],
                        env={**os.environ, "PYTHONPATH": blink_root},
                        timeout=90,
                        capture_output=True,
                    )
                    msg = "" if res.returncode == 0 else "Blink Face ID verification cancelled or denied."
                    self.finished_verify.emit(self.note_id, self.mode, res.returncode == 0, msg)
                    return
            except Exception:
                pass

        self.finished_verify.emit(self.note_id, self.mode, False, "Blink daemon is not running. Start Blink first.")


class NotezBridge(QObject):
    """QWebChannel bridge for settings, folder picking, and Blink Face ID locking."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._verify_thread = None

    @pyqtSlot(result=str)
    def getConfig(self):
        cfg = _load_settings()
        return json.dumps({
            "blinkInstalled": _is_blink_installed(),
            "exportDir": cfg.get("exportDir", ""),
        })

    @pyqtSlot(result=str)
    def chooseExportDir(self):
        cfg = _load_settings()
        start_dir = cfg.get("exportDir") or _default_downloads_dir()
        chosen = QFileDialog.getExistingDirectory(self.window, "Choose Default Export Folder", start_dir)
        if chosen:
            cfg["exportDir"] = chosen
            _save_settings(cfg)
            return chosen
        return ""

    @pyqtSlot(str, result=str)
    def setExportDir(self, path):
        clean = (path or "").strip()
        if clean:
            clean = os.path.expanduser(clean)
        cfg = _load_settings()
        cfg["exportDir"] = clean
        _save_settings(cfg)
        return clean

    @pyqtSlot(result=str)
    def loadData(self):
        try:
            with open(DATA_PATH, "r", encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""

    @pyqtSlot(str, result=bool)
    def saveData(self, raw_json):
        if not isinstance(raw_json, str) or not raw_json:
            return False
        try:
            data_dir = os.path.dirname(DATA_PATH)
            os.makedirs(data_dir, exist_ok=True)
            tmp_path = DATA_PATH + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(raw_json)
            os.replace(tmp_path, DATA_PATH)
            return True
        except OSError:
            return False

    @pyqtSlot(str, str, str)
    def verifyBlink(self, note_id, mode, note_title):
        if self._verify_thread and self._verify_thread.isRunning():
            return
        label = f"Notez: {(note_title or 'Untitled Note').strip()}"
        self._verify_thread = BlinkVerifyThread(note_id, mode, label, self)
        self._verify_thread.finished_verify.connect(self._on_blink_done)
        self._verify_thread.start()

    def _on_blink_done(self, note_id, mode, ok, error_msg):
        js = (
            f"window.onBlinkVerificationResult && window.onBlinkVerificationResult("
            f"{json.dumps(note_id)}, {json.dumps(mode)}, {json.dumps(bool(ok))}, {json.dumps(error_msg)});"
        )
        self.window.page.runJavaScript(js)


class NotezPage(QWebEnginePage):
    """WebEngine page handling mic permissions, external links, and PDF export."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.featurePermissionRequested.connect(self._on_permission_requested)
        self.printRequested.connect(self._on_print_requested)
        self.pdfPrintingFinished.connect(self._on_pdf_finished)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        # Open external http(s) links in the OS browser instead of leaving the local app.
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def _on_permission_requested(self, origin, feature):
        # Only grant microphone capture to the bundled local HTML file.
        if origin.isLocalFile() and feature == QWebEnginePage.Feature.MediaAudioCapture:
            self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionPolicy.PermissionGrantedByUser)
        else:
            self.setFeaturePermission(origin, feature, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser)

    def _on_print_requested(self):
        cfg = _load_settings()
        export_dir = (cfg.get("exportDir") or "").strip()
        filename = _safe_filename(self.title(), "pdf")
        if export_dir:
            try:
                os.makedirs(export_dir, exist_ok=True)
                self.printToPdf(os.path.join(export_dir, filename))
                return
            except OSError as exc:
                _show_toast(self, f"Export folder error: {exc}", is_error=True)
                return

        default_path = os.path.join(_default_downloads_dir(), filename)
        path, _ = QFileDialog.getSaveFileName(
            self.view(),
            "Export Note as PDF",
            default_path,
            "PDF Files (*.pdf);;All Files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        self.printToPdf(path)

    def _on_pdf_finished(self, file_path, ok):
        msg = f"Saved {file_path}" if ok else f"Failed to export {os.path.basename(file_path)}"
        _show_toast(self, msg, is_error=not ok)


class NotezApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1150, 750)
        icon = QApplication.windowIcon()
        if icon.isNull():
            icon = _load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)

        web_data_dir = os.path.join(os.path.dirname(DATA_PATH), "webengine")
        os.makedirs(web_data_dir, exist_ok=True)
        # Qt6's defaultProfile() is OffTheRecord; use an explicit named profile so WebEngine state persists.
        self.profile = QWebEngineProfile("Notez", self)
        self.profile.setPersistentStoragePath(os.path.join(web_data_dir, "storage"))
        self.profile.setCachePath(os.path.join(web_data_dir, "cache"))

        self.browser = QWebEngineView()
        self.page = NotezPage(self.profile, self.browser)
        self.browser.setPage(self.page)
        self.browser.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

        self.channel = QWebChannel(self.page)
        self.bridge = NotezBridge(self)
        self.channel.registerObject("notezBridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.profile.downloadRequested.connect(self._on_download_requested)

        # Load local HTML
        html_path = os.path.abspath(os.path.join(os.path.dirname(__file__), 'index.html'))
        self.browser.setUrl(QUrl.fromLocalFile(html_path))

        self.setCentralWidget(self.browser)

    def closeEvent(self, event):
        if self.bridge._verify_thread and self.bridge._verify_thread.isRunning():
            self.bridge._verify_thread.quit()
            self.bridge._verify_thread.wait(500)
        self.browser.setPage(None)
        self.page.deleteLater()
        self.profile.deleteLater()
        super().closeEvent(event)

    def _on_download_requested(self, download):
        raw_suggested = download.downloadFileName() or download.suggestedFileName() or "Note"
        stem, dot_ext = os.path.splitext(raw_suggested)
        ext = dot_ext.lstrip(".").lower()
        suggested = _safe_filename(stem, ext) if ext else re.sub(r'[\\/:*?"<>|]+', "_", raw_suggested)

        cfg = _load_settings()
        export_dir = (cfg.get("exportDir") or "").strip()
        if export_dir:
            try:
                os.makedirs(export_dir, exist_ok=True)
                path = os.path.join(export_dir, suggested)
                download.setDownloadDirectory(export_dir)
                download.setDownloadFileName(suggested)
                download.isFinishedChanged.connect(lambda p=path, d=download: self._notify_download_done(p, d))
                download.accept()
                return
            except OSError as exc:
                _show_toast(self.page, f"Export folder error: {exc}", is_error=True)
                download.cancel()
                return

        filters = {
            "png": "PNG Image (*.png);;All Files (*)",
            "jpg": "JPEG Image (*.jpg *.jpeg);;All Files (*)",
            "jpeg": "JPEG Image (*.jpeg *.jpg);;All Files (*)",
            "md": "Markdown (*.md);;All Files (*)",
        }.get(ext, "All Files (*)")

        default_path = os.path.join(_default_downloads_dir(), suggested)
        path, _ = QFileDialog.getSaveFileName(self, "Save Exported Note", default_path, filters)
        if not path:
            download.cancel()
            return
        if ext and not os.path.splitext(path)[1]:
            path += f".{ext}"

        download.setDownloadDirectory(os.path.dirname(path))
        download.setDownloadFileName(os.path.basename(path))
        download.isFinishedChanged.connect(lambda p=path, d=download: self._notify_download_done(p, d))
        download.accept()

    def _notify_download_done(self, path, download):
        if not download.isFinished():
            return
        ok = download.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted
        msg = f"Saved {path}" if ok else f"Failed to export {os.path.basename(path)}"
        _show_toast(self.page, msg, is_error=not ok)


if __name__ == '__main__':
    app = create_application(sys.argv)
    window = NotezApp()
    window.show()
    sys.exit(app.exec())