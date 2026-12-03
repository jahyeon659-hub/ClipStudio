# -*- coding: utf-8 -*-
"""대본 → 1부/2부/3부 구간 자동 추정 (clip-auto 의 CLAUDE.md 판단 기준을 규칙으로 옮김).

방송 구조: 티저 → 앵커 오프닝 → 1부 → 인서트 → 2부 → 인서트 → 3부 → 클로징
- 시작: "N부 (바로) 시작하겠습니다 / 시작합니다 / 진행하겠습니다" 문장이 시작되는 시각
        (일부/이부/삼부 로 적히거나 줄이 나뉘어도 찾음). 직전의 "예." "자," 부터 포함.
- 끝:   "…님이었습니다. 고맙습니다" 같은 끝 인사 → 게스트 답인사("감사합니다")까지 포함,
        바로 뒤 인서트는 제외. 여유분 없음.
- 게스트: 시작 소개("○○○ 평론가님 나오셨습니다")와 끝 인사의 이름을 비교. 다르면 '확인 필요'.
자동자막 시각은 ±1초쯤 어긋날 수 있어 화면에서 고칠 수 있게 함.
"""
import re

NUM = {"1": 1, "일": 1, "2": 2, "이": 2, "3": 3, "삼": 3, "4": 4, "사": 4}
START_RE = re.compile(r"(?<![0-9가-힣])([1-4]|일|이|삼|사)\s?부\s?(?:를|도)?\s?(?:바로\s?)?(?:시작|진행)")
LEAD_RE = re.compile(r"(?:^|[\s.,?!])((?:예|네|자)[.,]?)\s*(?:(?:예|네|자)[.,]?\s*)*$")
CLOSE_STRONG = re.compile(r"(?:이었|였|이셨|셨|했|오셨)습니다[.,]?\s*(?:예[.,]?\s*)?(?:고맙|감사)습니다")
CLOSE_WEAK = re.compile(r"고맙습니다")
REPLY_RE = re.compile(r"(감사|고맙|감습|수고)|^\W*(예|네|아|어)?\W*(예|네)?\W*$")
INTRO_END = re.compile(r"나오셨|모셨|모시고|모시겠|함께")
SURNAMES = set("김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉")
TITLE_RE = re.compile(r"^(평론|시사|정치|대변|대원|변호|기자|박사|교수|본부|회장|의원|위원|대표|작가|소장|원장|선임|"
                      r"리서치|전문|센터|연구|실장|국장|부장|총장|이사|고문|최고|어서|오십|나오|시작|하겠|바로|안녕)")


def _join(lines, i, n=2):
    return " ".join(l["text"] for l in lines[i:i + n])


def _time_at(lines, i, char_pos):
    """i번째 줄 안의 글자 위치 → 시각(다음 줄까지 균등 분배로 추정)."""
    t0 = lines[i]["t"]
    t1 = lines[i + 1]["t"] if i + 1 < len(lines) else t0 + 2
    ln = max(1, len(lines[i]["text"]))
    return t0 + min(max(t1 - t0, 0), 4) * (char_pos / ln)


def find_starts(lines):
    """[(부 번호, 시작 시각, 시작 줄 index, 소개 문장)]"""
    found = []
    for i, l in enumerate(lines):
        both = l["text"] + " " + (lines[i + 1]["text"] if i + 1 < len(lines) else "")
        m = START_RE.search(both)
        if not m:
            continue
        if m.start() >= len(l["text"]):  # 다음 줄에서 시작 — 그 줄에서 다시 찾게 둠
            continue
        part = NUM[m.group(1)]
        # 문장 시작: 같은 줄의 "예." "자," (없으면 이전 줄 끝의 "자")
        head = l["text"][:m.start()]
        lm = LEAD_RE.search(head)
        if lm:
            t = _time_at(lines, i, lm.start(1))
        elif i > 0 and re.search(r"(?:^|\s)(?:예|네|자)[.,]?\s*$", lines[i - 1]["text"]) and not head.strip():
            prev = lines[i - 1]["text"]
            t = _time_at(lines, i - 1, len(prev.rstrip()) - len(prev.rstrip().split()[-1]))
        else:
            t = _time_at(lines, i, m.start())
        intro = _join(lines, i, 4)
        found.append({"part": part, "t": round(t, 2), "i": i, "intro": intro})
    # 같은 부가 여러 번이면(티저·예고 등) 순서가 맞는 것만: 1→2→3 으로 증가하는 마지막 연쇄
    found.sort(key=lambda x: x["t"])
    best = []
    for f in found:
        if best and f["part"] <= best[-1]["part"]:
            if f["part"] == best[-1]["part"] and f["t"] - best[-1]["t"] < 60:
                continue  # 같은 문장이 두 줄에 걸쳐 잡힌 것
            # 번호가 줄면 새 연쇄 — 더 긴 쪽을 남김
            if f["part"] == 1:
                best = [f]
            continue
        best.append(f)
    return best


def find_end(lines, lo_i, hi_i, last_part):
    """lo_i(부 시작)~hi_i(다음 부 시작) 사이의 끝 인사 → (끝 시각, 끝 인사 줄 index, 근거)."""
    rng = range(lo_i + 1, min(hi_i, len(lines)))
    strong = [i for i in rng if CLOSE_STRONG.search(_join(lines, i - 1, 2))
              and CLOSE_WEAK.search(lines[i]["text"] + " " + (lines[i + 1]["text"] if i + 1 < len(lines) else ""))]
    # '…었습니다' 줄과 '고맙습니다' 줄이 다르면 '고맙습니다' 줄로 맞춤
    strong = [i if CLOSE_WEAK.search(lines[i]["text"]) else i + 1 for i in strong]
    why = "끝 인사"
    if strong:
        if last_part:  # 마지막 부: 클로징의 출연자 소개 반복을 피해 부 시작 10분 뒤 첫 끝 인사
            later = [i for i in strong if lines[i]["t"] - lines[lo_i]["t"] > 600]
            ci = later[0] if later else strong[-1]
        else:
            ci = strong[-1]
    else:
        weak = [i for i in rng if CLOSE_WEAK.search(lines[i]["text"]) and not lines[i]["turn"]]
        if last_part:
            weak = [i for i in weak if lines[i]["t"] - lines[lo_i]["t"] > 600]
        if not weak:
            return None, None, "끝 인사를 찾지 못함"
        ci = weak[0] if last_part else weak[-1]
        why = "끝 인사(약한 신호) — 확인 필요"
    # 게스트 답인사(짧은 감사 줄)까지 포함
    last, j = ci, ci + 1
    while j < len(lines) and lines[j]["t"] - lines[last]["t"] <= 4 and len(lines[j]["text"]) <= 16 \
            and REPLY_RE.search(lines[j]["text"]):
        last, j = j, j + 1
    nxt = lines[j]["t"] if j < len(lines) else lines[last]["t"] + 1.5
    end = nxt if nxt - lines[last]["t"] <= 2.5 else lines[last]["t"] + 1.5
    return round(end, 2), ci, why


def _tokens(text):
    out = []
    for w in re.findall(r"[가-힣]+", text):
        w = re.sub(r"(님|씨|사|이었습니다|였습니다|이셨습니다|셨습니다|이었|님이|님께서)$", "", w)
        out.append(w)
    return out


def _names(text):
    toks = _tokens(text)
    res = []
    for k, w in enumerate(toks):
        if len(w) == 3 and w[0] in SURNAMES and not TITLE_RE.match(w):
            nxt = " ".join(toks[k + 1:k + 6])
            if TITLE_RE.search(nxt) or re.search(r"(평론|대변|변호|기자|박사|교수|본부장|회장|의원|위원|대표|작가|소장|원장)", nxt):
                res.append(w)
    return res


def guests(intro, closing, body=""):
    """(이름 목록, 메모) — 소개와 끝 인사를 비교. 표기가 다르면 그 부에서 더 자주 나온 표기."""
    a = _names(re.split(r"시작(?:하겠습니다|합니다)?|진행하겠습니다", intro, 1)[-1].split("나오셨")[0]
               if INTRO_END.search(intro) else intro)
    b = _names(closing or "")
    names, notes = [], []
    for n in a:
        if n in names:
            continue
        if n in b or not b:
            names.append(n)
        else:
            alt = next((x for x in b if x[0] == n[0] or x[1:] == n[1:]), None)
            pick = n
            if alt and body.count(alt) > body.count(n):
                pick = alt
            names.append(pick)
            notes.append(f"{n}" + (f"/{alt}" if alt else "") + " 표기 확인 필요")
    if not names:
        names = [x for i, x in enumerate(b) if x not in b[:i]]
        if names:
            notes.append("시작 소개에서 이름을 못 찾아 끝 인사 기준 — 확인 필요")
        else:
            notes.append("게스트 이름을 찾지 못함 — 직접 입력해 주세요")
    if not b and a:
        notes.append("끝 인사에서 이름 확인 못 함")
    return names, "; ".join(notes)


def analyze(lines, duration=None, src=None):
    """[{part, start, end, guests[], name, note, intro, closing}]
    src(원본 영상)를 주면 시작·끝을 실제 말소리 경계(무음 틈)에 맞춤."""
    starts = find_starts(lines)
    parts = []
    for k, s in enumerate(starts):
        hi_i = starts[k + 1]["i"] if k + 1 < len(starts) else len(lines)
        end, ci, why = find_end(lines, s["i"], hi_i, k + 1 == len(starts))
        closing = _join(lines, ci - 2, 3) if ci is not None else ""
        if end is None:
            end = starts[k + 1]["t"] - 1 if k + 1 < len(starts) else (duration or lines[-1]["t"])
        body = " ".join(l["text"] for l in lines[s["i"]:(ci or hi_i) + 1])
        g, note = guests(s["intro"], closing, body)
        if why != "끝 인사":
            note = (why + ("; " + note if note else ""))
        if src:
            from . import audio
            try:
                ss = audio.snap_start(src, s["t"])
                if ss is not None:
                    s["t"] = ss
                if ci is not None:
                    se = audio.snap_end(src, end)
                    if se is not None:
                        end = se
            except Exception:
                pass
        name = f"클립{k + 1}_{s['part']}부" + ("_" + "_".join(g) if g else "")
        parts.append({"part": s["part"], "start": s["t"], "end": end, "guests": g, "name": name,
                      "note": note, "intro": s["intro"], "closing": closing})
    return parts
