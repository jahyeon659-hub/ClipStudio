# -*- coding: utf-8 -*-
"""작업(원본 1개 → 완성본 여러 편) 검증과 실행. 두 가지 방식:

클립 만들기 (mode="clip"):      하이라이트 → 본 영상 → 아웃트로들   (인트로·중간광고 없음)
방송 분할하기 (mode="broadcast"): 인트로 → 본 영상(→ 중간광고 → 뒷부분) → 아웃트로들
                                 중간광고는 1부(첫 클립)에만, 넣을지는 사용자가 선택.

작업 내용(spec):
{
  "mode": "clip" | "broadcast",
  "source": "D:\\\\원본.mp4", "output_dir": "D:\\\\결과", "use_gpu": false,
  "outro_ids": ["…", "…"],          # 붙일 아웃트로(소재 관리의 id, 이 순서대로)
  "use_intro": true,                # broadcast 만
  "clips": [{"name": "…", "start": "00:25:07", "end": "01:15:27",
             "hl_start": "00:40:01", "hl_end": "00:40:11",      # clip 만(비우면 하이라이트 없음)
             "midroll": "00:58:12.4"}]                          # broadcast 의 첫 클립만
}
- 원본 파일은 읽기만 함. 결과는 '이름.작업중.mp4' 로 만든 뒤 검증 후 '이름.mp4' 로 바꿈.
- 같은 이름의 파일이 이미 있으면 덮어쓰지 않고 '이름 (2).mp4' 처럼 저장.
"""
import shutil
import threading
import time
import traceback
from pathlib import Path

from . import assets_store, encoder, packager, probe, settings
from .ffmpeg_runner import Cancelled, run_ffmpeg
from .timecode import hms_to_sec, is_timecode, safe_name, sec_to_hms

MIDROLL_CLIP = 1          # 방송 분할하기: 중간광고는 첫 클립(1부)에만
HL_WARN_SEC = 30          # 하이라이트가 이보다 길면 참고 안내


class Prepared:
    """검증을 통과한 작업."""

    def __init__(self, spec, main, infos, clips, enc, out_dir):
        self.spec, self.main, self.infos = spec, main, infos
        self.clips, self.enc, self.out_dir = clips, enc, out_dir


def _tc_err(i, what, v):
    return f"{i}번 클립: {what} 시각 형식이 올바르지 않습니다: '{v}' (예: 01:25:07 또는 01:25:07.5)"


def validate(spec):
    """(오류 목록, 참고 목록, Prepared|None)."""
    errors, notes = [], []
    mode = spec.get("mode") or "clip"
    if mode not in ("clip", "broadcast"):
        return [f"알 수 없는 작업 방식: {mode}"], notes, None
    src = Path(str(spec.get("source") or ""))
    if not spec.get("source") or not src.is_file():
        return ["원본 영상 파일을 선택해 주세요."], notes, None
    main = probe.describe(src)
    if not main:
        return [f"원본 영상 정보를 읽을 수 없습니다: {src.name}"], notes, None
    dur = main["duration"]
    if not spec.get("output_dir"):
        errors.append("저장 폴더를 선택해 주세요.")
    out_dir = Path(str(spec.get("output_dir") or "."))

    # 소재
    try:
        sel = assets_store.select(intro=(mode == "broadcast" and spec.get("use_intro", True)),
                                  outro_ids=spec.get("outro_ids"),
                                  midroll=(mode == "broadcast"))
    except assets_store.AssetError as ex:
        return [str(ex)], notes, None

    clips_in = spec.get("clips") or []
    if not clips_in:
        errors.append("클립을 1개 이상 추가해 주세요.")
    clips, names = [], set()
    for i, c in enumerate(clips_in, 1):
        name = safe_name(c.get("name") or "")
        if not (c.get("name") or "").strip():
            errors.append(f"{i}번 클립: 이름을 입력해 주세요.")
        elif name.lower() in names:
            errors.append(f"{i}번 클립: 이름 '{name}' 이(가) 다른 클립과 같습니다.")
        names.add(name.lower())
        bad = False
        for k, what in (("start", "시작"), ("end", "끝")):
            if not is_timecode(c.get(k)):
                errors.append(_tc_err(i, what, c.get(k) or ""))
                bad = True
        if bad:
            continue
        s, e = hms_to_sec(c["start"]), hms_to_sec(c["end"])
        if e <= s:
            errors.append(f"{i}번 클립: 끝({c['end']})이 시작({c['start']})보다 빠르거나 같습니다.")
            continue
        if e > dur + 0.5:
            errors.append(f"{i}번 클립: 끝({c['end']})이 원본 길이({sec_to_hms(dur, 1)})를 넘습니다.")
            continue

        hl = None
        if mode == "clip":
            hs_t, he_t = str(c.get("hl_start") or "").strip(), str(c.get("hl_end") or "").strip()
            if hs_t or he_t:
                if not is_timecode(hs_t):
                    errors.append(_tc_err(i, "하이라이트 시작", hs_t))
                elif not is_timecode(he_t):
                    errors.append(_tc_err(i, "하이라이트 끝", he_t))
                else:
                    hs, he = hms_to_sec(hs_t), hms_to_sec(he_t)
                    if he <= hs:
                        errors.append(f"{i}번 클립: 하이라이트 끝이 하이라이트 시작보다 빠르거나 같습니다.")
                    elif he > dur + 0.5:
                        errors.append(f"{i}번 클립: 하이라이트 끝이 원본 길이를 넘습니다.")
                    else:
                        hl = (hs, he)
                        if he - hs > HL_WARN_SEC:
                            notes.append(f"{i}번 클립: 하이라이트가 {he - hs:.0f}초로 깁니다(보통 10초 내외).")
            else:
                notes.append(f"{i}번 클립: 하이라이트를 비워 두어 하이라이트 없이 만듭니다.")

        mid = None
        mid_txt = str(c.get("midroll") or "").strip()
        if mode == "broadcast" and mid_txt and i == MIDROLL_CLIP:
            if not is_timecode(mid_txt):
                errors.append(_tc_err(i, "중간광고", mid_txt))
            elif not sel["midroll"]:
                errors.append("1부에 중간광고를 넣으려면 소재 관리에서 중간광고 영상을 먼저 등록해 주세요.")
            else:
                mid = hms_to_sec(mid_txt)
                if not (s + packager.MIDROLL_MARGIN <= mid <= e - packager.MIDROLL_MARGIN):
                    errors.append(f"{i}번 클립: 중간광고 시각 {mid_txt} 은 클립 구간 안쪽"
                                  f"(시작 {packager.MIDROLL_MARGIN:.0f}초 후 ~ 끝 "
                                  f"{packager.MIDROLL_MARGIN:.0f}초 전)이어야 합니다.")
                    mid = None
        order = packager.plan_segments(sel["intro"], sel["outros"],
                                       sel["midroll"] if mid is not None else None, mid, hl)
        clips.append({"no": i, "name": name, "start": c["start"], "end": c["end"],
                      "s": s, "e": e, "mid": mid, "hl": hl, "order": order})
    if errors:
        return errors, notes, None

    # 소재 정보
    infos = {}
    for c in clips:
        for key, p in c["order"]:
            if key in ("HL", "MAIN", "MAIN_A", "MAIN_B") or not p or str(p) in infos:
                continue
            d = probe.describe(p)
            if not d:
                return [f"소재 파일을 읽을 수 없습니다: {Path(p).name}"], notes, None
            infos[str(p)] = d
    if mode == "broadcast" and not sel["intro"]:
        notes.append("인트로 없이 만듭니다.")
    if not sel["outros"]:
        notes.append("아웃트로 없이 만듭니다.")

    # 디스크 여유 공간(대략: 원본 비트레이트의 2배로 추정)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(out_dir).free
        total = sum(_weight(c, infos) for c in clips)
        need = (main["size"] / max(dur, 1)) * total * 2 if main["size"] else 0
        if need and free < need:
            notes.append(f"저장 폴더 여유 공간이 부족할 수 있습니다 (여유 {free / 1e9:.1f}GB, "
                         f"예상 {need / 1e9:.1f}GB).")
    except OSError as ex:
        return [f"저장 폴더를 만들 수 없습니다: {ex}"], notes, None

    use_gpu = spec.get("use_gpu")
    if use_gpu is None:
        use_gpu = settings.load()["use_gpu"]
    enc = encoder.choose(bool(use_gpu))
    if use_gpu and enc["id"] == "cpu":
        notes.append("이 PC에서 쓸 수 있는 그래픽카드 인코더가 없어 CPU로 처리합니다.")
    return [], notes, Prepared(spec, main, infos, clips, enc, out_dir)


def _weight(c, infos):
    """완성본 길이(초) — 진행률 가중치."""
    w = c["e"] - c["s"]
    for key, p in c["order"]:
        if key == "HL":
            w += p[1] - p[0]
        elif p and key not in ("MAIN", "MAIN_A", "MAIN_B"):
            w += infos[str(p)]["vdur"]
    return w


def _unique_path(out_dir, name):
    p = out_dir / f"{name}.mp4"
    n = 2
    while p.exists():
        p = out_dir / f"{name} ({n}).mp4"
        n += 1
    return p


class JobRunner:
    """한 번에 하나의 작업만 실행. 화면은 snapshot() 으로 상태를 읽음."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None
        self._state = self._idle()

    @staticmethod
    def _idle():
        return {"status": "idle", "mode": "", "progress": 0.0, "clip_index": 0, "clip_count": 0,
                "clip_name": "", "clip_progress": 0.0, "log": [], "results": [],
                "started": None, "finished": None, "output_dir": ""}

    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def snapshot(self):
        with self._lock:
            s = dict(self._state)
            s["log"] = list(s["log"])
            s["results"] = [dict(r) for r in s["results"]]
            if s["started"]:
                s["elapsed"] = (s["finished"] or time.time()) - s["started"]
            return s

    def _set(self, **kw):
        with self._lock:
            self._state.update(kw)

    def _log(self, msg):
        with self._lock:
            self._state["log"].append(msg)

    def start(self, spec):
        """검증 후 시작. 반환: {'ok', 'errors', 'notes'}"""
        if self.busy():
            return {"ok": False, "errors": ["이미 작업 중입니다."], "notes": []}
        errors, notes, prep = validate(spec)
        if errors:
            return {"ok": False, "errors": errors, "notes": notes}
        self._cancel.clear()
        st = self._idle()
        st.update(status="running", mode=spec.get("mode") or "clip", clip_count=len(prep.clips),
                  started=time.time(), output_dir=str(prep.out_dir))
        with self._lock:
            self._state = st
        for n in notes:
            self._log("[참고] " + n)
        self._thread = threading.Thread(target=self._run, args=(prep,), daemon=True)
        self._thread.start()
        return {"ok": True, "errors": [], "notes": notes}

    def cancel(self):
        if self.busy():
            self._cancel.set()
            self._log("취소하는 중…")

    # ---------- 실행 ----------
    def _run(self, prep):
        weights = [_weight(c, prep.infos) for c in prep.clips]
        total_w = sum(weights) or 1
        done_w = 0.0
        status = "done"
        logged = set()
        try:
            for idx, c in enumerate(prep.clips):
                for k, p in c["order"]:  # 소재 변환 내용은 소재마다 한 번만 알림
                    if p and k not in ("HL",) and str(p) in prep.infos and str(p) not in logged:
                        logged.add(str(p))
                        conv = packager.conversions(prep.infos[str(p)], prep.main)
                        if conv:
                            self._log(f"[변환] {packager.label(k)}: " + ", ".join(conv))
                self._set(clip_index=idx + 1, clip_name=c["name"], clip_progress=0.0)
                res = self._one(prep, c, lambda f, dw=done_w, w=weights[idx]: self._set(
                    clip_progress=f, progress=(dw + f * w) / total_w))
                with self._lock:
                    self._state["results"].append(res)
                done_w += weights[idx]
                self._set(progress=done_w / total_w)
            if any(r["status"] != "ok" for r in self.snapshot()["results"]):
                status = "error"
        except Cancelled:
            status = "cancelled"
            self._log("작업을 취소했습니다. 만들던 파일은 지웠습니다.")
        except Exception as ex:  # 예상 못 한 오류
            status = "error"
            self._log(f"[오류] {ex}")
            self._log(traceback.format_exc())
        self._set(status=status, finished=time.time())

    def _one(self, prep, c, on_progress):
        main = prep.main
        out = _unique_path(prep.out_dir, c["name"])
        tmp = out.with_name(out.stem + ".작업중.mp4")
        res = {"name": c["name"], "start": c["start"], "end": c["end"], "file": str(out),
               "status": "error", "message": "", "duration": None, "joins": [],
               "midroll": sec_to_hms(c["mid"], 2) if c["mid"] is not None else "",
               "highlight": (f"{sec_to_hms(c['hl'][0], 2)}~{sec_to_hms(c['hl'][1], 2)}" if c["hl"] else "")}
        enc = prep.enc
        audio_br = settings.load()["audio_bitrate"]
        while True:
            cmd, segs = packager.build_cmd(prep.spec["source"], c["s"], c["e"], main, c["order"],
                                           prep.infos, tmp, enc["args"], audio_br, c["mid"])
            want = sum(n for _, n in segs) / main["fps"]
            self._log(f"[{c['no']}] {c['name']}: " + " → ".join(packager.label(k) for k, _ in segs)
                      + f"  ({enc['label']})")
            try:
                code, err = run_ffmpeg(cmd, want, on_progress, self._cancel)
            except Cancelled:
                _rm(tmp)
                raise
            if code == 0 or enc["id"] == "cpu":
                break
            self._log(f"그래픽카드 인코딩 실패 → CPU로 다시 만듭니다. ({err.splitlines()[-1] if err else code})")
            _rm(tmp)
            enc = encoder.CPU

        if code != 0:
            _rm(tmp)
            res["message"] = "영상 만들기 실패: " + (err.splitlines()[-1] if err else f"코드 {code}")
            self._log(f"[실패] {c['name']}: {res['message']}")
            return res
        got = probe.describe(tmp)
        got_d = got["vdur"] if got else None
        tmp.replace(out)
        t, joins = 0, []
        for (a, n_a), (b, _) in zip(segs, segs[1:]):
            t += n_a
            joins.append(f"{sec_to_hms(t / main['fps'], 2)} {packager.label(a)}→{packager.label(b)}")
        res.update(duration=got_d, joins=joins, want=want)
        if got_d is not None and abs(got_d - want) <= 0.1:
            res["status"] = "ok"
            self._log(f"[완료] {out.name}  ({sec_to_hms(got_d, 1)})")
        else:
            res["message"] = f"길이 확인 필요 (목표 {want:.2f}초 / 실제 {got_d})"
            self._log(f"[확인필요] {out.name}: {res['message']}")
        return res


def _rm(p):
    for _ in range(10):
        try:
            Path(p).unlink(missing_ok=True)
            return
        except OSError:
            time.sleep(0.3)  # ffmpeg 종료 직후 파일이 잠깐 잠겨 있을 수 있음
