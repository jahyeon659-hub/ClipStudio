# -*- coding: utf-8 -*-
"""작업(원본 1개 → 완성본 여러 편) 검증과 실행.

작업 내용(spec):
{
  "source": "D:\\\\원본.mp4",
  "output_dir": "D:\\\\결과",
  "clips": [{"name": "클립1_1부_박상규", "start": "00:25:07", "end": "01:15:27", "midroll": "00:58:12.4"},
            {"name": "클립2_2부", "start": "01:16:08.5", "end": "02:06:23"}],
  "use_gpu": false
}
- 중간광고는 클립 1에만(기존 clip-auto 와 같음). 시점을 비워 두면 넣지 않음.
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

MIDROLL_CLIP = 1  # 중간광고는 이 번호의 클립에만


class Prepared:
    """검증을 통과한 작업."""

    def __init__(self, spec, main, active, infos, clips, enc, out_dir):
        self.spec, self.main, self.active, self.infos = spec, main, active, infos
        self.clips, self.enc, self.out_dir = clips, enc, out_dir


def validate(spec):
    """(오류 목록, 참고 목록, Prepared|None)."""
    errors, notes = [], []
    src = Path(str(spec.get("source") or ""))
    if not spec.get("source") or not src.is_file():
        return ["원본 영상 파일을 선택해 주세요."], notes, None
    main = probe.describe(src)
    if not main:
        return [f"원본 영상 정보를 읽을 수 없습니다: {src.name}"], notes, None
    dur = main["duration"]

    out_dir = Path(str(spec.get("output_dir") or ""))
    if not spec.get("output_dir"):
        errors.append("저장 폴더를 선택해 주세요.")

    try:
        active = assets_store.active()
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
        bad = [k for k in ("start", "end") if not is_timecode(c.get(k))]
        if bad:
            errors.append(f"{i}번 클립: {'시작' if 'start' in bad else '끝'} 시각 형식이 올바르지 않습니다 "
                          f"(예: 01:25:07 또는 01:25:07.5).")
            continue
        s, e = hms_to_sec(c["start"]), hms_to_sec(c["end"])
        if e <= s:
            errors.append(f"{i}번 클립: 끝({c['end']})이 시작({c['start']})보다 빠르거나 같습니다.")
            continue
        if e > dur + 0.5:
            errors.append(f"{i}번 클립: 끝({c['end']})이 원본 길이({sec_to_hms(dur, 1)})를 넘습니다.")
            continue
        mid = None
        mid_txt = str(c.get("midroll") or "").strip()
        if mid_txt and i == MIDROLL_CLIP:
            if not is_timecode(mid_txt):
                errors.append(f"{i}번 클립: 중간광고 시각 형식이 올바르지 않습니다.")
            elif not active["midroll"]:
                errors.append(f"{i}번 클립: 중간광고 시각을 입력했지만 사용할 중간광고 소재가 없습니다 "
                              f"(소재 관리에서 등록하거나 '사용'으로 바꿔 주세요).")
            else:
                mid = hms_to_sec(mid_txt)
                if not (s + packager.MIDROLL_MARGIN <= mid <= e - packager.MIDROLL_MARGIN):
                    errors.append(f"{i}번 클립: 중간광고 시각 {mid_txt} 은 클립 구간 안쪽"
                                  f"(시작 {packager.MIDROLL_MARGIN:.0f}초 후 ~ 끝 "
                                  f"{packager.MIDROLL_MARGIN:.0f}초 전)이어야 합니다.")
                    mid = None
        clips.append({"no": i, "name": name, "start": c["start"], "end": c["end"],
                      "s": s, "e": e, "mid": mid})
    if errors:
        return errors, notes, None

    # 소재 정보
    infos = {}
    paths_used = [p for p in [active["intro"], *active["outros"]] if p]
    if any(c["mid"] is not None for c in clips):
        paths_used.append(active["midroll"])
    for p in paths_used:
        d = probe.describe(p)
        if not d:
            return [f"소재 파일을 읽을 수 없습니다: {p.name}"], notes, None
        infos[str(p)] = d
    if not active["intro"]:
        notes.append("인트로: 사용 안 함")
    if not active["outros"]:
        notes.append("아웃트로: 사용 안 함")
    if active["midroll"] and all(c["mid"] is None for c in clips):
        notes.append("중간광고: 클립 1에 시각을 입력하지 않아 넣지 않습니다.")

    # 디스크 여유 공간(대략: 원본 비트레이트의 2배로 추정)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(out_dir).free
        extra = sum(i["vdur"] for i in infos.values())
        total = sum(c["e"] - c["s"] for c in clips) + extra * len(clips)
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
    return [], notes, Prepared(spec, main, active, infos, clips, enc, out_dir)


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
        return {"status": "idle", "progress": 0.0, "clip_index": 0, "clip_count": 0,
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
        st.update(status="running", clip_count=len(prep.clips), started=time.time(),
                  output_dir=str(prep.out_dir))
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
        main = prep.main
        # 전체 진행률: 클립별 출력 길이로 가중
        weights = []
        for c in prep.clips:
            w = c["e"] - c["s"]
            w += sum(prep.infos[str(p)]["vdur"] for p in
                     [prep.active["intro"], *prep.active["outros"]] if p)
            if c["mid"] is not None:
                w += prep.infos[str(prep.active["midroll"])]["vdur"]
            weights.append(w)
        total_w = sum(weights) or 1
        done_w = 0.0
        status = "done"
        try:
            for idx, c in enumerate(prep.clips):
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
        main, active = prep.main, prep.active
        order = packager.plan_segments(active["intro"], active["outros"], active["midroll"], c["mid"])
        out = _unique_path(prep.out_dir, c["name"])
        tmp = out.with_name(out.stem + ".작업중.mp4")
        res = {"name": c["name"], "start": c["start"], "end": c["end"], "file": str(out),
               "status": "error", "message": "", "duration": None, "joins": [],
               "midroll": sec_to_hms(c["mid"], 2) if c["mid"] is not None else ""}

        if c["no"] == prep.clips[0]["no"]:  # 소재 변환 내용은 첫 클립에서 한 번만 알림
            for k, p in order:
                if p:
                    conv = packager.conversions(prep.infos[str(p)], main)
                    if conv:
                        self._log(f"[변환] {packager.label(k)}: " + ", ".join(conv))

        enc = prep.enc
        audio_br = settings.load()["audio_bitrate"]
        while True:
            cmd, segs = packager.build_cmd(prep.spec["source"], c["s"], c["e"], main, order,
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
