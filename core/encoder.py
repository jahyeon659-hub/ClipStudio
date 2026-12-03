# -*- coding: utf-8 -*-
"""영상 인코더 선택.
기본: CPU libx264 veryfast / CRF 18 (기존 clip-auto 와 같음).
선택: "빠른 처리(그래픽카드)" — NVIDIA / Intel / AMD 중 실제로 되는 것을 시험해 사용, 실패하면 CPU 로."""
from . import paths
from .ffmpeg_runner import run_capture

CPU = {"id": "cpu", "label": "CPU (libx264)",
       "args": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]}

# 그래픽카드 인코더: CRF 18 과 비슷한 화질을 목표로 한 품질 기반 설정
GPU_CANDIDATES = [
    {"id": "h264_nvenc", "label": "NVIDIA (NVENC)",
     "args": ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr",
              "-cq", "19", "-b:v", "0", "-pix_fmt", "yuv420p"]},
    {"id": "h264_qsv", "label": "Intel (Quick Sync)",
     "args": ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", "20", "-pix_fmt", "nv12"]},
    {"id": "h264_amf", "label": "AMD (AMF)",
     "args": ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp",
              "-qp_i", "18", "-qp_p", "20", "-pix_fmt", "nv12"]},
]

_gpu_cache = None


def detect_gpu():
    """이 PC에서 실제로 동작하는 그래픽카드 인코더(첫 번째) 또는 None. 결과는 캐시."""
    global _gpu_cache
    if _gpu_cache is not None:
        return _gpu_cache or None
    found = {}
    for enc in GPU_CANDIDATES:
        try:
            code, _, _ = run_capture([paths.ffmpeg(), "-hide_banner", "-loglevel", "error",
                                      "-f", "lavfi", "-i", "color=s=640x360:r=30:d=0.3",
                                      *enc["args"], "-f", "null", "-"], timeout=30)
        except Exception:
            code = -1
        if code == 0:
            found = enc
            break
    _gpu_cache = found
    return found or None


def choose(use_gpu):
    """설정에 따라 인코더 반환. 그래픽카드를 원해도 안 되면 CPU."""
    if use_gpu:
        g = detect_gpu()
        if g:
            return g
    return CPU
