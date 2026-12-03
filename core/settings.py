# -*- coding: utf-8 -*-
"""사용자 설정(%APPDATA%\\ClipStudio\\settings.json). 업데이트 후에도 유지."""
import json
import threading
from pathlib import Path

from . import paths

DEFAULTS = {
    "output_dir": str(Path.home() / "Videos" / "ClipStudio"),
    "use_gpu": False,          # 빠른 처리(그래픽카드). 기본은 CPU veryfast/CRF18
    "audio_bitrate": "192k",
    "last_source_dir": "",
    "auto_update_check": True,
    "draft": None,             # 클립 만들기 마지막 화면(원본·클립 목록) — 다시 켜도 이어서
    "draft_broadcast": None,   # 방송 분할하기 마지막 화면
}
_lock = threading.Lock()


def _file():
    return paths.data_dir() / "settings.json"


def load():
    with _lock:
        try:
            s = json.loads(_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            s = {}
        return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}


def update(**kw):
    s = load()
    s.update({k: v for k, v in kw.items() if k in DEFAULTS})
    with _lock:
        _file().write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return s
