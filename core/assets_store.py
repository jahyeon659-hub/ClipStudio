# -*- coding: utf-8 -*-
"""소재(인트로 1개, 아웃트로 여러 개, 중간광고 1개) 보관함.

등록한 파일은 %APPDATA%\\ClipStudio\\assets\\ 로 복사해 보관(인터넷 업로드 없음).
목록·순서·사용 여부는 같은 폴더의 library.json. 프로그램 업데이트 후에도 유지됨.
원래 파일은 건드리지 않음.
"""
import json
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import paths, probe

SLOTS = ("intro", "outros", "midroll")
SLOT_LABEL = {"intro": "인트로", "outros": "아웃트로", "midroll": "중간광고"}
_lock = threading.RLock()


class AssetError(Exception):
    pass


def _dir():
    d = paths.data_dir() / "assets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _lib_file():
    return _dir() / "library.json"


def load():
    with _lock:
        try:
            lib = json.loads(_lib_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            lib = {}
        lib.setdefault("intro", None)
        lib.setdefault("midroll", None)
        lib.setdefault("outros", [])
        return lib


def _save(lib):
    f = _lib_file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(lib, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def item_path(item):
    return _dir() / item["file"]


def _make_item(src):
    src = Path(src)
    if not src.is_file():
        raise AssetError(f"파일이 없습니다: {src}")
    d = probe.describe(src)
    if not d:
        raise AssetError(f"영상 파일로 읽을 수 없습니다: {src.name}")
    item_id = uuid.uuid4().hex[:12]
    dest = _dir() / f"{item_id}{src.suffix.lower() or '.mp4'}"
    shutil.copy2(src, dest)
    try:
        issues = probe.edge_issues(dest, d["vdur"])
    except Exception:
        issues = []
    return {
        "id": item_id, "file": dest.name, "name": src.name, "enabled": True,
        "added": time.strftime("%Y-%m-%d %H:%M"),
        "duration": round(d["vdur"], 3), "summary": probe.summary(d),
        "w": d["w"], "h": d["h"], "dar": round(d["dar"], 4),
        "issues": issues,
    }


def _remove_file(item):
    try:
        item_path(item).unlink()
    except OSError:
        pass


def _find(lib, item_id):
    """(slot, index) — intro/midroll 은 index None."""
    for slot in ("intro", "midroll"):
        if lib[slot] and lib[slot]["id"] == item_id:
            return slot, None
    for i, it in enumerate(lib["outros"]):
        if it["id"] == item_id:
            return "outros", i
    raise AssetError("소재를 찾을 수 없습니다(이미 삭제됨).")


def add(slot, src):
    """intro/midroll 은 기존 것을 교체, outros 는 맨 뒤에 추가."""
    if slot not in SLOTS:
        raise AssetError(f"알 수 없는 소재 종류: {slot}")
    item = _make_item(src)  # 복사는 잠금 밖에서(오래 걸릴 수 있음)
    with _lock:
        lib = load()
        if slot == "outros":
            lib["outros"].append(item)
        else:
            if lib[slot]:
                _remove_file(lib[slot])
            lib[slot] = item
        _save(lib)
    return item


def replace(item_id, src):
    """같은 자리·사용 여부를 유지하고 파일만 교체."""
    new = _make_item(src)
    with _lock:
        lib = load()
        slot, i = _find(lib, item_id)
        old = lib[slot] if i is None else lib["outros"][i]
        new["enabled"] = old.get("enabled", True)
        _remove_file(old)
        if i is None:
            lib[slot] = new
        else:
            lib["outros"][i] = new
        _save(lib)
    return new


def remove(item_id):
    with _lock:
        lib = load()
        slot, i = _find(lib, item_id)
        if i is None:
            _remove_file(lib[slot])
            lib[slot] = None
        else:
            _remove_file(lib["outros"].pop(i))
        _save(lib)


def set_enabled(item_id, enabled):
    with _lock:
        lib = load()
        slot, i = _find(lib, item_id)
        (lib[slot] if i is None else lib["outros"][i])["enabled"] = bool(enabled)
        _save(lib)


def move(item_id, delta):
    """아웃트로 순서 바꾸기(delta=-1 위로, +1 아래로)."""
    with _lock:
        lib = load()
        slot, i = _find(lib, item_id)
        if slot != "outros":
            return
        j = i + int(delta)
        if 0 <= j < len(lib["outros"]):
            o = lib["outros"]
            o[i], o[j] = o[j], o[i]
            _save(lib)


def select(intro=True, outro_ids=None, midroll=True):
    """작업에 쓸 소재: {'intro': Path|None, 'outros': [Path...], 'midroll': Path|None}
    outro_ids: 붙일 아웃트로 id 목록(None 이면 전부). 순서는 소재 관리의 순서.
    지정한 아웃트로가 삭제됐거나 파일이 사라졌으면 AssetError."""
    lib = load()
    missing = []

    def path_of(it):
        if not it:
            return None
        p = item_path(it)
        if not p.exists():
            missing.append(it["name"])
        return p

    if outro_ids is None:
        outs = lib["outros"]
    else:
        want = [str(x) for x in outro_ids]
        known = {it["id"] for it in lib["outros"]}
        if any(x not in known for x in want):
            raise AssetError("선택한 아웃트로 중 소재 관리에서 삭제된 것이 있습니다. 아웃트로를 다시 골라 주세요.")
        outs = [it for it in lib["outros"] if it["id"] in want]
    res = {"intro": path_of(lib["intro"]) if intro else None,
           "midroll": path_of(lib["midroll"]) if midroll else None,
           "outros": [path_of(it) for it in outs]}
    if missing:
        raise AssetError("보관된 소재 파일이 없어졌습니다. 소재 관리에서 다시 등록해 주세요: " + ", ".join(missing))
    return res


def active():
    """완성본에 쓸 소재: {'intro': Path|None, 'outros': [Path...], 'midroll': Path|None}
    사용 안 함으로 둔 것은 빠짐. 파일이 사라졌으면 AssetError."""
    lib = load()
    missing = []

    def path_of(it):
        if not it or not it.get("enabled", True):
            return None
        p = item_path(it)
        if not p.exists():
            missing.append(it["name"])
        return p

    res = {
        "intro": path_of(lib["intro"]),
        "midroll": path_of(lib["midroll"]),
        "outros": [p for p in (path_of(it) for it in lib["outros"]) if p],
    }
    if missing:
        raise AssetError("보관된 소재 파일이 없어졌습니다. 다시 등록해 주세요: " + ", ".join(missing))
    return res
