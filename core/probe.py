# -*- coding: utf-8 -*-
"""영상 정보 읽기 (clip-auto/tools/package_clips.py 의 describe 를 가져옴)."""
import json
import re

from . import paths
from .ffmpeg_runner import run_capture


def ratio(s, default=None):
    """'30000/1001' 또는 '16:9' → float"""
    try:
        a, b = re.split(r"[/:]", str(s))
        a, b = float(a), float(b)
        return a / b if b else default
    except (ValueError, TypeError):
        return default


def probe_json(path):
    """ffprobe 결과(format + streams)를 dict로. 실패하면 None."""
    code, out, _ = run_capture([paths.ffprobe(), "-v", "error", "-show_format", "-show_streams",
                                "-of", "json", str(path)], timeout=60)
    try:
        return json.loads(out) if code == 0 else None
    except ValueError:
        return None


def _stream(info, kind):
    return next((s for s in info.get("streams", []) if s.get("codec_type") == kind), None)


def describe(path):
    """해상도/비율/fps/오디오/길이 정보. 영상이 아니면 None."""
    info = probe_json(path)
    if not info:
        return None
    v, au = _stream(info, "video"), _stream(info, "audio")
    if not v or not v.get("width"):
        return None
    w, h = int(v["width"]), int(v["height"])
    sar = ratio(v.get("sample_aspect_ratio"), 1.0) or 1.0
    fmt = info.get("format", {})
    vdur = float(v.get("duration") or fmt.get("duration") or 0)
    # 고정 프레임레이트(r_frame_rate)를 우선. 비정상 값이면 평균값 사용.
    fps_str = v.get("r_frame_rate")
    if not (1 <= (ratio(fps_str) or 0) <= 120):
        fps_str = v.get("avg_frame_rate")
    if not (1 <= (ratio(fps_str) or 0) <= 120):
        fps_str = "30/1"
    return {
        "w": w, "h": h, "sar": sar, "dar": w * sar / h,
        "fps": ratio(fps_str),
        "fps_str": fps_str,
        "vdur": vdur,
        "duration": float(fmt.get("duration") or vdur),
        "vcodec": v.get("codec_name"),
        "has_audio": au is not None,
        "acodec": au.get("codec_name") if au else None,
        "sr": int(au["sample_rate"]) if au and au.get("sample_rate") else None,
        "ch": int(au["channels"]) if au and au.get("channels") else None,
        "color": v.get("color_space"),
        "primaries": v.get("color_primaries"),
        "trc": v.get("color_transfer"),
        "size": int(fmt.get("size") or 0),
    }


def summary(d):
    """화면 표시용 한 줄 요약."""
    if not d:
        return "영상 정보를 읽을 수 없음"
    a = f", 오디오 {d['sr'] // 1000 if d['sr'] else '?'}kHz" if d["has_audio"] else ", 오디오 없음"
    return f"{d['w']}×{d['h']}, {d['fps']:.2f}fps, {d['vcodec']}{a}"


def edge_issues(path, dur):
    """앞뒤의 검은 화면·무음 구간(보고만, 자르지 않음)."""
    code, _, txt = run_capture([paths.ffmpeg(), "-hide_banner", "-nostats", "-i", str(path),
                                "-vf", "blackdetect=d=0.03:pix_th=0.10",
                                "-af", "silencedetect=n=-50dB:d=0.1", "-f", "null", "-"])
    found = []
    for m in re.finditer(r"black_start:([\d.]+) black_end:([\d.]+)", txt):
        found.append(("검은 화면", float(m.group(1)), float(m.group(2))))
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", txt)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", txt)]
    for i, st in enumerate(starts):
        found.append(("무음", st, ends[i] if i < len(ends) else dur))
    out = []
    for kind, st, en in found:
        if st <= 0.05:
            out.append(f"앞 {kind} {en - st:.2f}초")
        elif en >= dur - 0.05:
            out.append(f"끝 {kind} {en - st:.2f}초")
    return out
