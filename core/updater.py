# -*- coding: utf-8 -*-
"""자동 업데이트: 공개 GitHub Releases 에서 새 버전 확인 → (사용자 동의 후) 설치 파일 받기 → 설치.

- 토큰 없이 공개 API 만 사용. 프로그램 안에 비밀 정보 없음.
- 릴리스에 'ClipStudio-Setup-<버전>.exe' 파일이 있어야 함(build.ps1 이 만듦).
- 설치는 사용자 폴더(%LOCALAPPDATA%\\Programs\\ClipStudio)라 관리자 권한이 필요 없음.
- 소재·설정(%APPDATA%\\ClipStudio)은 설치 폴더와 달라 업데이트해도 유지됨.
- 시험용: CLIPSTUDIO_UPDATE_URL 로 '최신 릴리스' JSON 주소를 바꿀 수 있음.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from .version import VERSION

REPO = "jahyeon659-hub/ClipStudio"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET_RE = re.compile(r"^ClipStudio-Setup-[\d.]+\.exe$", re.I)
UA = {"User-Agent": "ClipStudio-Updater", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


def parse_version(v):
    nums = re.findall(r"\d+", str(v))
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - len(nums[:3]))


def is_installed():
    """설치판(PyInstaller)으로 실행 중인지. 개발 실행이면 설치하지 않음."""
    return bool(getattr(sys, "frozen", False))


def check(timeout=10):
    """{'available', 'current', 'latest', 'notes', 'url', 'size', 'name'}"""
    url = os.environ.get("CLIPSTUDIO_UPDATE_URL") or LATEST_URL
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            rel = json.loads(r.read().decode("utf-8-sig"))
    except urllib.error.HTTPError as ex:
        if ex.code == 404:  # 아직 릴리스가 없음
            return {"available": False, "current": VERSION, "latest": None}
        raise UpdateError(f"업데이트 정보를 가져오지 못했습니다 (HTTP {ex.code}).")
    except Exception as ex:
        raise UpdateError(f"업데이트 서버에 연결하지 못했습니다: {ex}")
    latest = str(rel.get("tag_name") or "").lstrip("vV")
    asset = next((a for a in rel.get("assets", []) if ASSET_RE.match(a.get("name", ""))), None)
    available = bool(latest and asset and not rel.get("draft") and not rel.get("prerelease")
                     and parse_version(latest) > parse_version(VERSION))
    return {"available": available, "current": VERSION, "latest": latest or None,
            "notes": rel.get("body") or "", "url": asset["browser_download_url"] if asset else None,
            "size": asset.get("size") if asset else None, "name": asset["name"] if asset else None}


def download(info, on_progress=None, cancel_event=None):
    """설치 파일을 임시 폴더에 받음. 반환: 파일 경로."""
    if not info.get("url"):
        raise UpdateError("받을 설치 파일이 없습니다.")
    d = Path(tempfile.gettempdir()) / "ClipStudio-update"
    d.mkdir(exist_ok=True)
    out = d / info["name"]
    part = out.with_suffix(".part")
    req = urllib.request.Request(info["url"], headers={"User-Agent": UA["User-Agent"]})
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or info.get("size") or 0)
            got = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise UpdateError("업데이트를 취소했습니다.")
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if on_progress and total:
                    on_progress(got / total)
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    except Exception as ex:
        part.unlink(missing_ok=True)
        raise UpdateError(f"설치 파일을 받지 못했습니다: {ex}")
    if info.get("size") and part.stat().st_size != info["size"]:
        part.unlink(missing_ok=True)
        raise UpdateError("받은 파일 크기가 맞지 않습니다. 다시 시도해 주세요.")
    with open(part, "rb") as f:
        if f.read(2) != b"MZ":
            part.unlink(missing_ok=True)
            raise UpdateError("받은 파일이 설치 파일이 아닙니다.")
    part.replace(out)
    return out


def launch_installer(path):
    """설치 파일을 진행 창만 보이게(/SILENT) 실행. 설치가 끝나면 새 버전이 자동으로 켜짐.
    호출한 쪽은 바로 프로그램을 종료해야 함(파일 교체를 위해)."""
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                     creationflags=flags, close_fds=True)
