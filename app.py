# -*- coding: utf-8 -*-
"""ClipStudio 실행 파일: 화면(ui/)과 핵심 기능(core/)을 연결.

개발 중 실행:  python app.py        (CLIPSTUDIO_DEBUG=1 이면 개발자 도구)
"""
import functools
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import webview

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import assets_store, encoder, jobs, media_server, paths, probe, settings, updater  # noqa: E402
from core.version import VERSION  # noqa: E402

VIDEO_TYPES = ("영상 파일 (*.mp4;*.mov;*.mkv;*.m4v;*.ts;*.webm)", "모든 파일 (*.*)")


def api_call(fn):
    """화면에 {ok: true, ...} 또는 {ok: false, error: '...'} 로 돌려줌."""
    @functools.wraps(fn)
    def wrap(self, *a, **kw):
        try:
            r = fn(self, *a, **kw)
            return {"ok": True, **(r if isinstance(r, dict) else {"value": r})}
        except (assets_store.AssetError, updater.UpdateError, FileNotFoundError, ValueError) as ex:
            return {"ok": False, "error": str(ex)}
        except Exception as ex:
            traceback.print_exc()
            return {"ok": False, "error": f"예상하지 못한 오류: {ex}"}
    return wrap


class Api:
    def __init__(self):
        self._window = None
        self._runner = jobs.JobRunner()
        self._upd = {"state": "idle"}
        self._upd_cancel = threading.Event()

    # ---------- 공통 ----------
    def _pick_file(self, start_dir=""):
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, directory=start_dir or "",
                                            allow_multiple=False, file_types=VIDEO_TYPES)
        return r[0] if r else None

    @api_call
    def init(self):
        return {"version": VERSION, "settings": settings.load(), "library": assets_store.load(),
                "data_dir": str(paths.data_dir())}

    @api_call
    def detect_gpu(self):
        g = encoder.detect_gpu()
        return {"gpu": g["label"] if g else None}

    @api_call
    def set_setting(self, key, value):
        return {"settings": settings.update(**{key: value})}

    @api_call
    def open_path(self, path, select=False):
        p = Path(path)
        if select and p.exists():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(p if p.is_dir() else p.parent))

    # ---------- 원본 / 저장 폴더 ----------
    @api_call
    def pick_source(self):
        s = settings.load()
        f = self._pick_file(s["last_source_dir"])
        if not f:
            return {"cancelled": True}
        settings.update(last_source_dir=str(Path(f).parent))
        return self._source_info(f)

    @api_call
    def load_source(self, path):
        if not Path(path).is_file():
            raise FileNotFoundError(f"원본 파일이 없습니다: {path}")
        return self._source_info(path)

    def _source_info(self, f):
        d = probe.describe(f)
        if not d:
            raise ValueError(f"영상 파일로 읽을 수 없습니다: {Path(f).name}")
        return {"path": str(f), "name": Path(f).name, "summary": probe.summary(d),
                "duration": d["duration"], "fps": d["fps"], "url": media_server.url_for(f)}

    @api_call
    def pick_output_dir(self):
        s = settings.load()
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=s["output_dir"])
        if not r:
            return {"cancelled": True}
        return {"settings": settings.update(output_dir=r[0] if isinstance(r, (list, tuple)) else r)}

    @api_call
    def save_draft(self, draft):
        settings.update(draft=draft)

    # ---------- 소재 ----------
    @api_call
    def asset_add(self, slot):
        f = self._pick_file()
        if not f:
            return {"cancelled": True}
        item = assets_store.add(slot, f)
        return {"library": assets_store.load(), "item": item}

    @api_call
    def asset_replace(self, item_id):
        f = self._pick_file()
        if not f:
            return {"cancelled": True}
        item = assets_store.replace(item_id, f)
        return {"library": assets_store.load(), "item": item}

    @api_call
    def asset_remove(self, item_id):
        assets_store.remove(item_id)
        return {"library": assets_store.load()}

    @api_call
    def asset_toggle(self, item_id, enabled):
        assets_store.set_enabled(item_id, enabled)
        return {"library": assets_store.load()}

    @api_call
    def asset_move(self, item_id, delta):
        assets_store.move(item_id, delta)
        return {"library": assets_store.load()}

    @api_call
    def asset_url(self, item_id):
        lib = assets_store.load()
        for it in [lib["intro"], lib["midroll"], *lib["outros"]]:
            if it and it["id"] == item_id:
                return {"url": media_server.url_for(assets_store.item_path(it)), "name": it["name"]}
        raise assets_store.AssetError("소재를 찾을 수 없습니다.")

    @api_call
    def media_url(self, path):
        return {"url": media_server.url_for(path)}

    # ---------- 작업 ----------
    @api_call
    def check_job(self, spec):
        errors, notes, _ = jobs.validate(spec)
        return {"errors": errors, "notes": notes}

    @api_call
    def start_job(self, spec):
        if self._upd.get("state") in ("downloading", "installing"):
            raise ValueError("업데이트를 받는 중입니다. 업데이트가 끝난 뒤 시작해 주세요.")
        return self._runner.start(spec)

    @api_call
    def cancel_job(self):
        self._runner.cancel()

    @api_call
    def job_status(self):
        return {"job": self._runner.snapshot()}

    # ---------- 업데이트 ----------
    @api_call
    def check_update(self):
        return {"update": updater.check(), "installed": updater.is_installed()}

    @api_call
    def start_update(self):
        """설치 파일 받기 시작(백그라운드). 작업 중에는 하지 않음."""
        if self._busy():
            raise ValueError("완성본을 만드는 중에는 업데이트할 수 없습니다. 작업이 끝난 뒤 다시 시도해 주세요.")
        if not updater.is_installed():
            raise ValueError("개발용 실행에서는 업데이트를 설치하지 않습니다.")
        if self._upd.get("state") == "downloading":
            return {}
        info = updater.check()
        if not info["available"]:
            raise ValueError("이미 최신 버전입니다.")
        self._upd = {"state": "downloading", "progress": 0.0, "latest": info["latest"], "error": ""}
        self._upd_cancel.clear()

        def work():
            try:
                path = updater.download(info, lambda f: self._upd.update(progress=f), self._upd_cancel)
                if self._busy():  # 받는 사이 작업을 시작했으면 설치 보류
                    self._upd.update(state="error", error="작업 중이라 설치를 미뤘습니다. 다시 눌러 주세요.")
                    return
                self._upd.update(state="installing", progress=1.0)
                updater.launch_installer(path)
                self._window.destroy()  # 설치 파일이 프로그램 파일을 바꿀 수 있게 종료
            except updater.UpdateError as ex:
                self._upd.update(state="error", error=str(ex))
        threading.Thread(target=work, daemon=True).start()
        return {}

    @api_call
    def update_status(self):
        return {"upd": dict(self._upd)}

    @api_call
    def cancel_update(self):
        self._upd_cancel.set()

    def _busy(self):
        return self._runner.busy()


_mutex = None


def single_instance():
    """이미 켜져 있으면 그 창을 앞으로 가져오고 False. (두 개가 동시에 작업·업데이트하지 않게)"""
    global _mutex
    if sys.platform != "win32":
        return True
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32")
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]

    def try_lock():
        h = k32.CreateMutexW(None, False, "Local\\ClipStudio-single-instance")
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS: 다른 ClipStudio 가 켜져 있음
            k32.CloseHandle(h)
            return None
        return h

    # 업데이트 직후에는 이전 프로그램이 닫히는 중일 수 있어 몇 초 다시 시도
    for _ in range(20):
        h = try_lock()
        if h:
            _mutex = h
            return True
        w = u32.FindWindowW(None, "ClipStudio")
        if w:
            u32.ShowWindow(w, 9)  # SW_RESTORE
            u32.SetForegroundWindow(w)
            return False
        time.sleep(0.25)
    return False


def main():
    if not single_instance():
        return
    api = Api()
    window = webview.create_window(
        "ClipStudio", url=str(paths.UI_DIR / "index.html"), js_api=api,
        width=1280, height=860, min_size=(1000, 700), background_color="#f5f6f8")
    api._window = window

    def on_closing():
        if api._busy():
            ok = window.create_confirmation_dialog(
                "작업 중", "완성본을 만드는 중입니다. 종료하면 작업이 취소됩니다. 종료할까요?")
            if not ok:
                return False
            api._runner.cancel()
        return True

    window.events.closing += on_closing
    # 업데이트 설치 후 자동 실행될 때 최소화 상태로 뜨는 경우가 있어 항상 보통 창으로
    window.events.shown += lambda: window.restore()
    webview.start(http_server=True, debug=bool(os.environ.get("CLIPSTUDIO_DEBUG")))
    # 창을 닫으며 취소한 경우 ffmpeg 가 끝날 때까지 잠깐 기다림(만들던 파일 정리)
    if api._runner._thread:
        api._runner._thread.join(timeout=10)


if __name__ == "__main__":
    main()
