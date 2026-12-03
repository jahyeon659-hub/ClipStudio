# -*- coding: utf-8 -*-
"""유튜브 자막 → 타임스탬프 대본 (clip-auto/tools/prepare.py, clean_vtt.py 에서 가져옴).

- 영상은 받지 않고 자막(.vtt)만 받음(yt-dlp). 원본 영상은 사용자가 PC에서 고름.
- 자동자막의 반복 줄·태그를 정리해 [{t: 초, text: 문장, turn: 화자 전환 표시(»)}] 목록으로 만듦.
- 자막 파일(.vtt/.srt)을 직접 불러올 수도 있음.
- yt-dlp 는 유튜브 변경으로 자주 고장 나므로 사용자 데이터 폴더에 복사해 두고, 실패하면 스스로 업데이트 후 재시도.
"""
import html
import json
import re
import shutil
from pathlib import Path

from . import paths
from .ffmpeg_runner import run_capture

TIME_RE = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(\d{1,2}):(\d{2}):(\d{2})[.,](\d{3})")
TAG_RE = re.compile(r"<[^>]+>")
YT_RE = re.compile(r"(?:youtube\.com/(?:watch\?v=|live/|shorts/|embed/)|youtu\.be/)([\w-]{11})")


class TranscriptError(Exception):
    pass


def video_id(url):
    m = YT_RE.search(url or "")
    if not m:
        raise TranscriptError("유튜브 링크 형식이 아닙니다. 예: https://www.youtube.com/watch?v=XXXXXXXXXXX")
    return m.group(1)


def _ytdlp():
    """사용자 폴더의 yt-dlp(스스로 업데이트 가능). 없으면 프로그램에 포함된 것을 복사."""
    tools = paths.data_dir() / "tools"
    tools.mkdir(exist_ok=True)
    mine = tools / "yt-dlp.exe"
    if not mine.exists():
        try:
            src = paths.tool("yt-dlp")
        except FileNotFoundError:
            raise TranscriptError("자막 도구(yt-dlp)를 찾을 수 없습니다. 프로그램을 다시 설치해 주세요.")
        shutil.copy2(src, mine)
    return str(mine)


def _run_ytdlp(args, timeout=180):
    code, out, err = run_capture([_ytdlp(), *args], timeout=timeout)
    return code, out, err


def fetch(url, work_dir, log=print):
    """유튜브 링크 → (정보 dict, vtt 경로). 이미 받은 자막이 있으면 다시 받지 않음."""
    vid = video_id(url)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    info_f = work / "info.json"
    vtts = sorted(work.glob("subs*.vtt"))
    if info_f.exists() and vtts:
        return json.loads(info_f.read_text(encoding="utf-8")), vtts[0]

    def attempt():
        # --print 만 쓰면 '시뮬레이션'이 되어 자막을 저장하지 않으므로 --no-simulate 필요
        code, out, err = _run_ytdlp(["--skip-download", "--no-simulate", "--encoding", "utf-8",
                                     "--no-warnings", "--no-playlist",
                                     "--print", "%(id)s\t%(duration)s\t%(title)s",
                                     "--write-subs", "--write-auto-subs", "--sub-langs", "ko",
                                     "--sub-format", "vtt", "-o", str(work / "subs.%(ext)s"),
                                     f"https://www.youtube.com/watch?v={vid}"])
        return code, out, err

    log("자막 받는 중…")
    code, out, err = attempt()
    if code != 0:
        log("자막 받기 실패 → 자막 도구 업데이트 후 다시 시도합니다.")
        _run_ytdlp(["-U"], timeout=120)
        code, out, err = attempt()
    line = [l for l in out.splitlines() if "\t" in l]
    if code != 0 or not line:
        tail = (err.strip().splitlines() or ["알 수 없는 오류"])[-1]
        raise TranscriptError(f"영상 정보를 가져오지 못했습니다: {tail}")
    _id, dur, title = line[-1].split("\t", 2)
    info = {"id": _id, "title": title, "url": url,
            "duration": float(dur) if dur not in ("NA", "None", "") else None}
    vtts = sorted(work.glob("subs*.vtt"))
    if not vtts:
        raise TranscriptError("이 영상에는 한국어 자막이 아직 없습니다. 라이브 직후라면 자동자막이 생기기까지 "
                              "수십 분~몇 시간 걸릴 수 있습니다. 나중에 다시 시도하거나 자막 파일을 직접 불러오세요.")
    info_f.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info, vtts[0]


def _to_sec(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_subtitle(path):
    """.vtt / .srt → [{t, text, turn}] (자동자막 중복 제거)."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    cues, cur_start, cur_lines = [], None, []
    for line in text.splitlines():
        m = TIME_RE.search(line)
        if m:
            if cur_start is not None:
                cues.append((cur_start, cur_lines))
            cur_start, cur_lines = _to_sec(*m.groups()[:4]), []
            continue
        if cur_start is None or line.strip().isdigit():
            continue
        clean = html.unescape(TAG_RE.sub("", line)).replace(">>", "»").strip()
        if clean:
            cur_lines.append(clean)
    if cur_start is not None:
        cues.append((cur_start, cur_lines))
    out, last = [], None
    for start, lines in cues:
        for ln in lines:
            if ln == last or (out and ln == out[-1]["raw"]):
                continue
            out.append({"t": round(start, 3), "raw": ln})
            last = ln
    res = []
    for o in out:
        raw = o["raw"]
        res.append({"t": o["t"], "turn": raw.startswith("»"), "text": raw.lstrip("» ").strip()})
    if not res:
        raise TranscriptError("자막 파일에서 문장을 찾지 못했습니다.")
    return res
