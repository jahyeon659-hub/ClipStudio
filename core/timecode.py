# -*- coding: utf-8 -*-
"""시각 문자열 변환, 파일명 정리 (clip-auto/tools/common.py 에서 가져옴)."""
import re

_TC_RE = re.compile(r"^\s*(\d+:){0,2}\d+(\.\d+)?\s*$")


def is_timecode(t):
    return bool(_TC_RE.match(str(t or "")))


def hms_to_sec(t):
    """'HH:MM:SS(.s)', 'MM:SS', 'SS' → 초. 형식이 틀리면 ValueError."""
    t = str(t).strip()
    if not is_timecode(t):
        raise ValueError(f"시각 형식이 올바르지 않습니다: {t!r} (예: 01:25:07 또는 01:25:07.5)")
    parts = [float(p) for p in t.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


def sec_to_hms(sec, decimals=0):
    """초 → 'HH:MM:SS' (decimals>0 이면 소수점 포함)."""
    if decimals:
        sec = round(float(sec), decimals)
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{s:0{3 + decimals}.{decimals}f}"
    sec = int(round(sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def safe_name(name, maxlen=80):
    """Windows 파일명으로 쓸 수 없는 문자 제거."""
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "", str(name))
    name = re.sub(r"\s+", " ", name).strip().rstrip(".")
    return name[:maxlen] or "clip"
