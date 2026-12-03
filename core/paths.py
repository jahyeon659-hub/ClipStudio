# -*- coding: utf-8 -*-
"""프로그램 경로: 사용자 데이터 폴더, 포함된 ffmpeg, 화면 파일."""
import os
import shutil
import sys
from pathlib import Path

APP_NAME = "ClipStudio"

# 설치(PyInstaller) 실행이면 압축 해제 폴더, 개발 중이면 clip-studio 폴더
if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

UI_DIR = BASE_DIR / "ui"


def data_dir():
    """소재·설정 보관 폴더. 프로그램 업데이트·재설치 후에도 유지(%APPDATA%\\ClipStudio).
    시험용으로 CLIPSTUDIO_DATA 환경변수로 바꿀 수 있음."""
    d = os.environ.get("CLIPSTUDIO_DATA")
    if d:
        p = Path(d)
    else:
        p = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def _tool(name):
    """프로그램에 포함된 bin/ 의 실행파일을 우선, 없으면 PATH 에서 찾음."""
    for cand in (BASE_DIR / "bin" / f"{name}.exe", BASE_DIR / "bin" / name):
        if cand.exists():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"{name} 를 찾을 수 없습니다. 프로그램을 다시 설치해 주세요.")


tool = _tool


def ffmpeg():
    return _tool("ffmpeg")


def ffprobe():
    return _tool("ffprobe")
