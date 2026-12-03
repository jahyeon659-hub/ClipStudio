# -*- coding: utf-8 -*-
"""완성본 한 편 만들기: 인트로 → 본 영상(→ 중간광고 → 본 영상 뒷부분) → 아웃트로들.

clip-auto/tools/package_clips.py 의 build_cmd 를 일반화한 것:
- 모든 소재를 본 영상 기준(해상도·fps·픽셀포맷·색 태그·샘플레이트·채널)으로 통일 후 concat 재인코딩.
- 각 구간을 프레임 수/샘플 수로 정확히 맞춰 연결 지점에 틈·싱크 밀림 없음.
- 중간광고: 본 영상을 한 번만 읽어 같은 프레임/샘플 경계에서 둘로 나눔(빠짐·반복 없음).
- 달라진 점: 화면 비율이 다른 소재는 중단하지 않고 비율 유지 + 검은 여백으로 맞춤.
             소재 구성(인트로/아웃트로 개수/중간광고)은 보관함 설정을 따름.
"""
from . import paths

MIDROLL_MARGIN = 5.0  # 본 영상 시작/끝에서 이 초 이내에는 광고를 넣지 않음


def needs_pad(info, main):
    return abs(info["dar"] - main["dar"]) > 0.01


def _video_fit(info, main):
    """소재를 본 영상 크기로 맞추는 필터(끝에 ',' 포함) — 같으면 빈 문자열."""
    W, H = main["w"], main["h"]
    if needs_pad(info, main):
        f = ""
        if abs(info.get("sar", 1.0) - 1.0) > 0.001:  # 정사각형이 아닌 픽셀은 먼저 펴기
            f += "scale=trunc(iw*sar/2)*2:ih,setsar=1,"
        return f + (f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:"
                    f"flags=lanczos,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,")
    if (info["w"], info["h"]) != (W, H):
        return f"scale={W}:{H}:flags=lanczos,"
    return ""


def plan_segments(intro, outros, midroll_path, mid, highlight=None):
    """구성 순서. 각 항목은 ('HL'|'MAIN'|'MAIN_A'|'MAIN_B'|'intro'|'midroll'|'outroN', 경로|(시작,끝)|None).
    클립 만들기:   하이라이트 → 본 영상 → 아웃트로들
    방송 분할하기: 인트로 → 본 영상(→ 중간광고 → 본 영상 뒷부분) → 아웃트로들"""
    order = []
    if highlight:
        order.append(("HL", tuple(highlight)))
    if intro:
        order.append(("intro", intro))
    if mid is None:
        order.append(("MAIN", None))
    else:
        order += [("MAIN_A", None), ("midroll", midroll_path), ("MAIN_B", None)]
    order += [(f"outro{i}", p) for i, p in enumerate(outros, 1)]
    return order


LABELS = {"MAIN": "본 영상", "MAIN_A": "본 영상 앞부분", "MAIN_B": "본 영상 뒷부분",
          "HL": "하이라이트", "intro": "인트로", "midroll": "중간광고"}


def label(key):
    if key.startswith("outro"):
        return "아웃트로" + key[5:]
    return LABELS.get(key, key)


def build_cmd(src, s, e, main, order, infos, out, enc_args, audio_bitrate="192k", mid=None):
    """ffmpeg 명령과 구간 목록[(이름, 프레임 수)] 반환.
    order: plan_segments() 결과, infos: {경로문자열: describe 결과}, mid: 원본 기준 광고 시각(초)."""
    W, H, FPS, FPS_STR = main["w"], main["h"], main["fps"], main["fps_str"]
    SR = main["sr"] or 48000
    CH = main["ch"] or 2
    layout = {1: "mono", 2: "stereo"}.get(CH, f"{CH}c")

    # 색 정보 태그를 본 영상 기준으로 통일(픽셀 값은 그대로).
    cs = main.get("color") or "bt709"
    prim = main.get("primaries") or "bt709"
    trc = main.get("trc") or "bt709"
    params = (f"setparams=field_mode=prog:range=tv:color_primaries={prim}:"
              f"color_trc={trc}:colorspace={cs}")

    def chains(k, info, n, smp):
        v = f"[{k}:v:0]{params},setpts=PTS-STARTPTS,"
        v += _video_fit(info, main)
        v += (f"setsar=1,fps={FPS_STR},format=yuv420p,"
              f"tpad=stop=-1:stop_mode=clone,trim=end_frame={n},setpts=PTS-STARTPTS")
        if info["has_audio"]:
            a = (f"[{k}:a:0]asetpts=PTS-STARTPTS,aresample={SR},"
                 f"aformat=sample_fmts=fltp:channel_layouts={layout},"
                 f"apad,atrim=end_sample={smp},asetpts=PTS-STARTPTS")
        else:
            a = (f"anullsrc=r={SR}:cl={layout},atrim=end_sample={smp},"
                 f"asetpts=PTS-STARTPTS")
        return v, a

    inputs, fc, cat, segs = [], [], [], []
    k = 0
    n_main = max(1, round((e - s) * FPS))
    for key, path in order:
        if key == "MAIN_B":
            cat.append("[vmb][amb]")
            continue
        if key == "HL":
            # 하이라이트: 원본의 다른 구간을 따로 읽어 프레임/샘플 개수로 정확히 자름
            hs, he = path
            inputs += ["-ss", f"{hs:.3f}", "-t", f"{he - hs + 1:.3f}", "-i", str(src)]
            n = max(1, round((he - hs) * FPS))
            v, a = chains(k, main, n, round(n / FPS * SR))
            fc += [v + f"[v{k}]", a + f"[a{k}]"]
            cat.append(f"[v{k}][a{k}]")
            segs.append((key, n))
            k += 1
            continue
        if key in ("MAIN", "MAIN_A"):
            # 앞뒤 1초 여유만 읽고, 필터에서 프레임/샘플 개수로 정확히 자름
            inputs += ["-ss", f"{s:.3f}", "-t", f"{e - s + 1:.3f}", "-i", str(src)]
            smp = round(n_main / FPS * SR)
            v, a = chains(k, main, n_main, smp)
            if key == "MAIN":
                fc += [v + f"[v{k}]", a + f"[a{k}]"]
                cat.append(f"[v{k}][a{k}]")
                segs.append((key, n_main))
            else:
                n1 = round((mid - s) * FPS)
                smp1 = round(n1 / FPS * SR)
                fc += [v + ",split=2[vsa][vsb]",
                       f"[vsa]trim=end_frame={n1},setpts=PTS-STARTPTS[vma]",
                       f"[vsb]trim=start_frame={n1},setpts=PTS-STARTPTS[vmb]",
                       a + ",asplit=2[asa][asb]",
                       f"[asa]atrim=end_sample={smp1},asetpts=PTS-STARTPTS[ama]",
                       f"[asb]atrim=start_sample={smp1},asetpts=PTS-STARTPTS[amb]"]
                cat.append("[vma][ama]")
                segs.append(("MAIN_A", n1))
                segs.append(None)  # 중간광고 자리(아래에서 채움)
                segs.append(("MAIN_B", n_main - n1))
        else:
            info = infos[str(path)]
            inputs += ["-i", str(path)]
            n = max(1, round(info["vdur"] * FPS))
            smp = round(n / FPS * SR)
            v, a = chains(k, info, n, smp)
            fc += [v + f"[v{k}]", a + f"[a{k}]"]
            cat.append(f"[v{k}][a{k}]")
            if key == "midroll":
                segs[segs.index(None)] = (key, n)
            else:
                segs.append((key, n))
        k += 1
    fc.append("".join(cat) + f"concat=n={len(cat)}:v=1:a=1[v][a]")

    color = ["-colorspace", cs, "-color_primaries", prim, "-color_trc", trc, "-color_range", "tv"]
    cmd = [paths.ffmpeg(), "-nostdin", "-y", "-hide_banner", "-loglevel", "error",
           *inputs, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
           *enc_args, "-r", FPS_STR, *color,
           "-c:a", "aac", "-b:a", audio_bitrate, "-ar", str(SR), "-ac", str(CH),
           "-movflags", "+faststart", str(out)]
    return cmd, segs


def conversions(info, main):
    """소재를 본 영상에 맞추며 바뀌는 점(표시용)."""
    conv = []
    if needs_pad(info, main):
        conv.append(f"화면 비율 다름 {info['w']}×{info['h']} → 검은 여백 넣어 {main['w']}×{main['h']}")
    elif (info["w"], info["h"]) != (main["w"], main["h"]):
        conv.append(f"{info['w']}×{info['h']} → {main['w']}×{main['h']}")
    if abs(info["fps"] - main["fps"]) > 0.01:
        conv.append(f"{info['fps']:.2f}fps → {main['fps']:.2f}fps")
    if info["has_audio"] and main["sr"] and info["sr"] != main["sr"]:
        conv.append(f"{info['sr']}Hz → {main['sr']}Hz")
    if not info["has_audio"]:
        conv.append("오디오 없음 → 무음 트랙")
    return conv
