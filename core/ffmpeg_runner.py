# -*- coding: utf-8 -*-
"""ffmpeg/ffprobe 실행: 콘솔 창 없이, 진행률 읽기, 취소."""
import subprocess
import sys
import threading
from collections import deque

# 설치판(GUI)에서 ffmpeg 실행 시 검은 콘솔 창이 뜨지 않게
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


class Cancelled(Exception):
    """사용자가 작업을 취소함."""


def _decode(b):
    b = b or b""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp949", errors="replace")


def run_capture(cmd, timeout=None):
    """짧은 명령(ffprobe 등)을 실행하고 (returncode, stdout, stderr) 반환."""
    r = subprocess.run([str(c) for c in cmd], capture_output=True, timeout=timeout,
                       stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    return r.returncode, _decode(r.stdout), _decode(r.stderr)


def run_ffmpeg(cmd, total_sec=None, on_progress=None, cancel_event=None):
    """ffmpeg 를 실행하며 진행률(0~1)을 on_progress 로 알림.
    cmd 에는 '-progress pipe:1 -nostats' 를 이 함수가 붙임.
    cancel_event 가 set 되면 ffmpeg 를 종료하고 Cancelled 를 던짐.
    반환: (returncode, 오류 메시지 마지막 줄들)"""
    cmd = [str(c) for c in cmd]
    out_path = cmd[-1]
    full = cmd[:-1] + ["-progress", "pipe:1", "-nostats", out_path]
    p = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    err_tail = deque(maxlen=30)

    def read_err():
        for line in p.stderr:
            s = _decode(line).strip()
            if s:
                err_tail.append(s)

    t_err = threading.Thread(target=read_err, daemon=True)
    t_err.start()

    def watch_cancel():
        if cancel_event is None:
            return
        while p.poll() is None:
            if cancel_event.wait(0.2):
                try:
                    p.kill()
                except OSError:
                    pass
                return

    t_cancel = threading.Thread(target=watch_cancel, daemon=True)
    t_cancel.start()

    for line in p.stdout:
        s = _decode(line).strip()
        if s.startswith("out_time_us=") or s.startswith("out_time_ms="):
            # out_time_ms 도 실제로는 마이크로초 단위(ffmpeg 의 오래된 이름)
            try:
                us = int(s.split("=", 1)[1])
            except ValueError:
                continue
            if on_progress and total_sec:
                on_progress(max(0.0, min(1.0, us / 1e6 / total_sec)))
        elif s == "progress=end" and on_progress:
            on_progress(1.0)
    p.wait()
    t_err.join(timeout=2)
    if cancel_event is not None and cancel_event.is_set():
        raise Cancelled()
    return p.returncode, "\n".join(err_tail)
