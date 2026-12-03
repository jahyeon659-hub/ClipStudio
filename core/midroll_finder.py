# -*- coding: utf-8 -*-
"""1부 중간광고 위치 후보 찾기 (clip-auto/tools/find_midroll.py 를 옮김).

기준: 1부의 '앵커 최종 질문'(끝 인사 전 앵커가 마지막으로 던진 질문, 보충 질문이 있으면 그 보충 질문)이
끝난 직후, 패널 답변 직전. 질문 끝~답변 시작 사이 실제 무음 틈의 가운데를 광고 시점으로 제안.
영상은 만들지 않고 후보만 돌려줌 — 사용자가 고르기 전에는 넣지 않음.
"""
import re

from . import audio

Q_END = re.compile(r"(\?|보세요|보십니까|봅니까|십니까|습니까|니까|나요|까요|세요|가요|건가요|는지요|"
                   r"을까|겠어요|어떻게요|어떠세요|어때요|합니까|됩니까|있나|없나|셨어요|"
                   r"궁금(해지더라고요|하더라고요|합니다|하네요|해요)|여쭙겠습니다|여쭤볼게요)\s*[.?]?\s*$")
TOPIC_RE = re.compile(r"(살펴보겠습니다|살펴볼게요|살펴보죠|짚어 ?보겠|짚어 ?볼게|짚어 ?보죠|넘어가 ?(겠|볼|죠)|"
                      r"(이야기|얘기)(를)? ?해 ?보(겠|죠|자)|마지막으로|다음 (주제|소식|이슈|얘기)|화제를|"
                      r"이번에는|이번엔)")
TOPIC_EXCLUDE = re.compile(r"댓글|좋아요|구독")
FOLLOW_RE = re.compile(r"여쭤|여쭙|질문 하나|하나만 더|한 가지 (더|마저)|묻고 싶|물어보")
CLOSING_RE = re.compile(r"(님이었습니다|고맙습니다|감사합니다)")
BACKCHANNEL_RE = re.compile(r"^((음|예|네|어|아|응|그렇죠|맞습니다|맞아요|그렇습니다)[.!,?]?\s*)+$")
ANCHOR_Q_SPAN = (3, 60)
ANSWER_MIN = 15
MIN_CLEAN_GAP = 0.15


def _is_bc(l):
    return bool(BACKCHANNEL_RE.match(l["text"]))


def _before(lines, qi):
    return " ".join(l["text"] for l in lines[max(0, qi - 2): qi + 1])


def _after(lines, ai):
    txt = " ".join(l["text"] for l in lines[ai: ai + 3])
    m = re.search(r"^.{8,}?(?:[.?!]|다\s)", txt)
    return (m.group(0) if m else txt).strip()


def _anchor_reason(lines, c, first_after_topic):
    qi, ai = c["qi"], c["ai"]
    if c["follow"]:
        return "보충 질문 신호"
    if first_after_topic:
        return "마지막 주제 첫 질문"
    if not lines[ai]["turn"]:
        return None
    p = next((i for i in range(qi, -1, -1) if lines[i]["turn"] and not _is_bc(lines[i])), None)
    if p is None:
        return None
    span = lines[qi]["t"] - lines[p]["t"]
    a0 = next((j for j in range(ai, len(lines)) if not _is_bc(lines[j])), ai)
    nxt = next((j for j in range(a0 + 1, len(lines)) if lines[j]["turn"] and not _is_bc(lines[j])), len(lines) - 1)
    ans = lines[nxt]["t"] - lines[a0]["t"]
    if ANCHOR_Q_SPAN[0] <= span <= ANCHOR_Q_SPAN[1] and ans >= ANSWER_MIN:
        return f"질문 {span:.0f}초 + 답변 {ans:.0f}초"
    return None


def _candidates(lines, lo, hi):
    topic_t = None
    for l in lines:
        if lo <= l["t"] <= hi and TOPIC_RE.search(l["text"]) and not TOPIC_EXCLUDE.search(l["text"]):
            topic_t = l["t"]
    cands = []
    for qi, l in enumerate(lines):
        if not (lo <= l["t"] <= hi) or not Q_END.search(l["text"]) or CLOSING_RE.search(l["text"]):
            continue
        ai = next((j for j in range(qi + 1, min(qi + 5, len(lines)))
                   if lines[j]["turn"] and lines[j]["t"] - l["t"] <= 8), None)
        if ai is None:
            ai = qi + 1 if qi + 1 < len(lines) else None
        if ai is None:
            continue
        follow = any(FOLLOW_RE.search(x["text"]) for x in lines[max(0, qi - 20): qi + 1]
                     if l["t"] - x["t"] <= 45)
        c = {"qi": qi, "ai": ai, "follow": follow}
        if cands and cands[-1]["ai"] == ai:
            cands[-1] = c
        else:
            cands.append(c)
    return cands, topic_t


def _analyse(src, lines, c, fps):
    q, a = lines[c["qi"]], lines[c["ai"]]
    w0 = q["t"] - 0.5
    w1 = max(a["t"], q["t"] + 1) + 2.5
    gaps, _ = audio.find_gaps(src, w0, w1)
    res = {"question_end": _before(lines, c["qi"]), "answer_start": _after(lines, c["ai"])}
    if not gaps:
        res.update(verdict="겹침 — 무음 틈 없음(깔끔히 자르기 어려움)", cut=None, gap=0.0, ok=False)
        return res
    best = max(gaps, key=lambda g: (g[1] - g[0]) - 0.15 * abs((g[0] + g[1]) / 2 - a["t"]))
    g = best[1] - best[0]
    cut = round(((best[0] + best[1]) / 2) * fps) / fps
    ok = g >= MIN_CLEAN_GAP
    res.update(cut=round(cut, 3), gap=round(g, 2), ok=ok,
               verdict=("깔끔함" if g >= 0.3 else "가능(틈 짧음, 미리보기로 확인 권장)") if ok
               else "겹침 — 틈이 너무 짧음(깔끔히 자르기 어려움)")
    return res


def find(src, lines, start, end, fps, max_n=5):
    """1부(start~end) 끝부분 15분에서 후보 목록. 1번 = 앵커 최종 질문(추천)."""
    lo, hi = max(start, end - 15 * 60), end - 30
    # 자동자막 시각은 실제 말보다 늦게 찍히는 경향 → 기존 clip-auto 처럼 초 단위로 내림해 사용(검증된 동작)
    sub = [dict(l, t=float(int(l["t"]))) for l in lines if lo - 30 <= l["t"] <= hi + 30]
    if not sub:
        return []
    cands, topic_t = _candidates(sub, lo, hi)
    first_q = next((c["qi"] for c in cands if topic_t is not None and sub[c["qi"]]["t"] >= topic_t), None)
    anchors = []
    for c in cands:
        why = _anchor_reason(sub, c, c["qi"] == first_q)
        if why:
            c["why"] = why
            anchors.append(c)
    if topic_t is not None:
        anchors = [c for c in anchors if sub[c["qi"]]["t"] >= topic_t] or anchors
    anchors = sorted(anchors, key=lambda c: c["qi"], reverse=True)[:max_n]
    out, seen = [], set()
    for c in anchors:
        r = _analyse(src, sub, c, fps)
        if r.get("cut") is not None and r["cut"] in seen:
            continue
        seen.add(r.get("cut"))
        r["role"] = ("앵커 최종 질문(추천)" if not out else "이전 앵커 질문") + f" · {c['why']}"
        out.append(r)
    return out


def check_at(src, lines, t, fps):
    """사용자가 정한 시각 점검(시각은 바꾸지 않음): 말 중간인지, 앞뒤 문장."""
    gaps, _ = audio.find_gaps(src, t - 2, t + 2)
    inside = next((g for g in gaps if g[0] <= t <= g[1]), None)
    before = [l for l in lines if l["t"] <= t][-2:]
    after = [l for l in lines if l["t"] > t][:2]
    res = {"cut": round(round(t * fps) / fps, 3),
           "question_end": " ".join(l["text"] for l in before),
           "answer_start": " ".join(l["text"] for l in after)}
    if inside:
        res.update(verdict=f"무음 틈 안({inside[1] - inside[0]:.2f}초) — 깔끔함", ok=True)
    elif gaps:
        near = min(gaps, key=lambda g: abs((g[0] + g[1]) / 2 - t))
        res.update(verdict=f"말소리 중간일 수 있음 — 가까운 무음 틈 가운데 {(near[0] + near[1]) / 2:.2f}초", ok=False,
                   suggest=round((near[0] + near[1]) / 2, 3))
    else:
        res.update(verdict="주변 ±2초에 무음 틈 없음 — 말 중간일 수 있음", ok=False)
    return res
