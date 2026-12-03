# -*- coding: utf-8 -*-
"""원본 오디오 음량 분석: 말 사이 무음 틈 찾기 (clip-auto/tools/find_midroll.py 에서 가져옴)."""
import array
import math
import subprocess
import sys

from . import paths

SR = 16000
HOP = 0.02            # 분석 단위(초)
GAP_DROP_DB = 18      # 말소리 기준(상위 10%)보다 이만큼 작으면 무음
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def audio_db(src, t0, t1):
    """원본 [t0, t1] 오디오 → 20ms 단위 dB 목록."""
    t0 = max(0.0, t0)
    cmd = [paths.ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", f"{t0:.3f}",
           "-t", f"{max(0.1, t1 - t0):.3f}", "-i", str(src), "-map", "0:a:0", "-ac", "1", "-ar", str(SR),
           "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW).stdout
    smp = array.array("h")
    smp.frombytes(raw[: len(raw) // 2 * 2])
    step = int(SR * HOP)
    dbs = []
    for i in range(0, len(smp) - step + 1, step):
        seg = smp[i:i + step]
        rms = math.sqrt(sum(x * x for x in seg) / step) or 1e-9
        dbs.append(20 * math.log10(rms / 32768))
    return dbs


def find_gaps(src, w0, w1, pad=4.0):
    """[w0, w1] 안의 무음 틈 [(시작, 끝, 깊이dB)] 과 말소리 기준 dB."""
    a0 = max(0.0, w0 - pad)
    dbs = audio_db(src, a0, w1 + pad)
    if not dbs:
        return [], None
    ref = sorted(dbs)[int(len(dbs) * 0.9)]
    thr = ref - GAP_DROP_DB
    gaps, st = [], None
    for i, d in enumerate(dbs + [0.0]):
        if d < thr and i < len(dbs):
            st = i if st is None else st
        elif st is not None:
            g0, g1 = a0 + st * HOP, a0 + i * HOP
            if g1 - g0 >= 0.06 and g1 > w0 and g0 < w1:
                gaps.append((g0, g1, ref - min(dbs[st:i])))
            st = None
    return gaps, ref


def snap_start(src, t, before=3.0, after=0.6, min_gap=0.12):
    """t 근처에서 말이 시작되는 지점(직전 무음 틈의 끝)으로 맞춤. 못 찾으면 None."""
    gaps, _ = find_gaps(src, t - before, t + after, pad=2.0)
    cands = [g for g in gaps if g[1] - g[0] >= min_gap and t - before <= g[1] <= t + after]
    if not cands:
        return None
    # 앞 영상→앵커 전환의 쉼(0.25초 이상)을 우선: "예. ○부 시작…" 의 짧은 쉼에서 자르지 않게
    long_ = [g for g in cands if g[1] - g[0] >= 0.25]
    g = max(long_ or cands, key=lambda g: g[1])
    return round(max(g[0], g[1] - 0.05), 2)


def snap_end(src, t, before=1.5, after=0.4, min_gap=0.12):
    """t(자막 기준 끝 추정) 직전에서 말이 끝나는 지점(무음 틈의 시작)으로 맞춤. 못 찾으면 None.
    답인사 중간의 짧은 쉼에서 자르지 않도록, 끝 추정 바로 앞의 가장 늦은 쉼(0.25초 이상 우선)을 고름."""
    gaps, _ = find_gaps(src, t - before, t + after, pad=2.0)
    cands = [g for g in gaps if g[1] - g[0] >= min_gap and t - before <= g[0] <= t + after]
    if not cands:
        return None
    long_ = [g for g in cands if g[1] - g[0] >= 0.25]
    g = max(long_ or cands, key=lambda g: g[0])
    return round(min(g[1], g[0] + 0.1), 2)
