"use strict";
/* ClipStudio 화면. 파이썬 쪽(app.py Api)은 window.pywebview.api 로 호출.
   작업 화면 2개(클립 만들기 / 방송 분할하기)는 같은 틀(wsHTML)로 만들고 W.clip / W.broadcast 에 상태를 둠. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const S = { settings: {}, library: { intro: null, midroll: null, outros: [] }, job: null, polling: null, version: "" };
const W = {};  // mode → 작업 화면 상태

// ---------- 공통 ----------
async function call(name, ...args) {
  try {
    const r = await window.pywebview.api[name](...args);
    if (r && r.ok === false && r.error) toast(r.error, true);
    return r || { ok: false };
  } catch (e) {
    toast("오류: " + e, true);
    return { ok: false, error: String(e) };
  }
}
async function call_quiet(name, ...args) {  // 인터넷이 안 돼도 조용히 넘어감
  try { return await window.pywebview.api[name](...args); } catch (e) { return null; }
}
let toastTimer;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (err ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), err ? 6000 : 2500);
}
// 브라우저 기본 confirm 대신(제목에 주소가 보임) 프로그램 안의 확인 창
function ask(text, title = "확인", yes = "확인") {
  return new Promise((resolve) => {
    $("#askTitle").textContent = title; $("#askText").textContent = text; $("#askYes").textContent = yes;
    $("#ask").classList.remove("hidden");
    const done = (v) => { $("#ask").classList.add("hidden"); $("#askYes").onclick = $("#askNo").onclick = null; resolve(v); };
    $("#askYes").onclick = () => done(true);
    $("#askNo").onclick = () => done(false);
  });
}
async function withBusy(text, fn) {
  $("#busyText").textContent = text; $("#busy").classList.remove("hidden");
  try { return await fn(); } finally { $("#busy").classList.add("hidden"); }
}

// 시각: "HH:MM:SS(.ss)" <-> 초
function parseTc(t) {
  t = String(t ?? "").trim();
  if (!/^(\d+:){0,2}\d+(\.\d+)?$/.test(t)) return NaN;
  return t.split(":").map(Number).reduce((a, b) => a * 60 + b, 0);
}
function fmtTc(sec, dec = 2) {
  if (!isFinite(sec)) return "";
  sec = Math.max(0, Math.round(sec * 10 ** dec) / 10 ** dec);
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  const ss = dec ? s.toFixed(dec).padStart(3 + dec, "0") : String(Math.floor(s)).padStart(2, "0");
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${ss}`;
}
function fmtDur(sec) {
  if (!isFinite(sec) || sec < 0) return "";
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
  return h ? `${h}시간 ${m}분 ${s}초` : m ? `${m}분 ${s}초` : `${s}초`;
}
function lenOf(a, b) {
  const s = parseTc(a), e = parseTc(b);
  return isFinite(s) && isFinite(e) && e > s ? e - s : NaN;
}

// ---------- 탭 ----------
$$(".tab").forEach((b) => b.addEventListener("click", () => {
  $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
  $$("video").forEach((v) => v.pause());
}));

// ---------- 작업 화면 틀 ----------
function wsHTML(mode) {
  const bc = mode === "broadcast";
  const setBtns = bc
    ? `<button class="btn sm primary-ghost" data-set="start">시작으로</button>
       <button class="btn sm primary-ghost" data-set="end">끝으로</button>
       <button class="btn sm primary-ghost setMid" data-set="midroll">중간광고 시점으로</button>`
    : `<button class="btn sm primary-ghost" data-set="start">시작으로</button>
       <button class="btn sm primary-ghost" data-set="end">끝으로</button>
       <button class="btn sm hl-ghost" data-set="hl_start">하이라이트 시작</button>
       <button class="btn sm hl-ghost" data-set="hl_end">하이라이트 끝</button>`;
  return `
  <p class="muted lead">${bc
    ? "원본 영상과 유튜브 링크로 자막(타임스탬프+대사)을 받아 1부·2부·3부로 나누고, 각 부에 <b>인트로 → 본 영상 → 아웃트로</b>를 붙입니다. 1부에는 중간광고를 넣을 수 있습니다."
    : "원본에서 타임스탬프로 지정한 구간만 잘라 <b>하이라이트 → 본 영상 → 아웃트로</b> 순서로 완성본을 만듭니다. 인트로·중간광고는 들어가지 않습니다."}</p>
  <div class="grid">
    <div class="col-left">
      <div class="card">
        <div class="card-head">
          <h2>원본 영상</h2>
          <button class="btn btnSource">원본 선택…</button>
        </div>
        <div class="empty srcEmpty">원본 영상 파일을 선택하세요. 원본 파일은 수정되지 않습니다.</div>
        <div class="srcBox hidden">
          <div class="src-name"></div>
          <div class="muted small src-info"></div>
          <video class="player" controls preload="metadata"></video>
          <div class="seekbar">
            <span class="now">00:00:00.00</span>
            <span class="steps">
              <button class="btn sm" data-seek="-5">−5초</button>
              <button class="btn sm" data-seek="-1">−1초</button>
              <button class="btn sm" data-seek="-0.1">−0.1</button>
              <button class="btn sm" data-seek="0.1">+0.1</button>
              <button class="btn sm" data-seek="1">+1초</button>
              <button class="btn sm" data-seek="5">+5초</button>
            </span>
          </div>
          <div class="setbar">
            <span class="muted small">현재 위치를 <b class="selLabel">1번 클립</b>의</span>
            ${setBtns}
          </div>
        </div>
      </div>
      ${bc ? `
      <div class="card">
        <div class="card-head"><h2>대본</h2>
          <span class="muted small lineCount"></span></div>
        <div class="row tight">
          <input type="text" class="txt scriptFind" placeholder="대본 검색 (예: 부 시작, 님이었습니다, 고맙습니다)">
          <button class="btn sm scriptNow">현재 위치로</button>
        </div>
        <div class="script"><div class="empty">자막을 받으면 여기에 타임스탬프와 대사가 나옵니다. 줄을 누르면 그 위치로 이동합니다.</div></div>
      </div>` : ""}
    </div>

    <div class="col-right">
      ${bc ? `
      <div class="card">
        <h2>자막 받아 1부·2부·3부 나누기</h2>
        <div class="row tight">
          <input type="text" class="txt ytUrl" placeholder="유튜브 링크 (예: https://www.youtube.com/watch?v=…)">
          <button class="btn primary btnAnalyze">자막 받아 분석</button>
        </div>
        <div class="row tight small">
          <span class="muted bcStatus">원본을 먼저 고르면 나눈 경계를 실제 말소리에 맞춥니다.</span>
          <span class="spacer"></span>
          <button class="btn sm btnSubFile">자막 파일 불러오기…</button>
        </div>
      </div>` : ""}
      <div class="card">
        <div class="card-head">
          <h2>${bc ? "나눈 구간" : "클립 목록"}</h2>
          <button class="btn btnAddClip">+ ${bc ? "구간" : "클립"} 추가</button>
        </div>
        <table class="clips">
          <thead><tr><th></th><th>#</th><th>이름</th><th>시작</th><th>끝</th><th>길이</th><th></th></tr></thead>
          <tbody class="clipRows"></tbody>
        </table>
        <div class="muted small hint">시각은 <code>01:25:07</code> 또는 <code>01:25:07.5</code>처럼 입력합니다. 시각 옆 ▶ 를 누르면 그 위치로 이동합니다.
          ${bc ? "자동자막은 이름을 자주 틀리니 메모에 '확인 필요'가 있으면 이름을 고쳐 주세요."
               : "하이라이트(10초 내외)는 완성본 맨 앞에 들어갑니다. 비워 두면 하이라이트 없이 만듭니다."}</div>
      </div>
      ${bc ? `
      <div class="card">
        <div class="card-head"><h2>1부 중간광고</h2>
          <label class="check toggle"><input type="checkbox" class="useMid"> 넣기</label></div>
        <div class="midNone muted small">넣지 않습니다. 넣으려면 '넣기'를 선택하세요.</div>
        <div class="midBox hidden">
          <div class="row tight">
            <span class="label">광고 시점</span>
            <div class="tcwrap"><input type="text" class="tc midTc" placeholder="00:00:00"><button class="go midGo" title="이 위치로 이동">▶</button></div>
            <button class="btn sm midCheck">이 시점 점검</button>
            <span class="spacer"></span>
            <button class="btn sm primary-ghost midFind">후보 찾기</button>
          </div>
          <div class="muted small">기준: 1부 앵커의 <b>최종 질문</b>이 끝난 직후, 패널 답변 직전. 후보를 들어 보고 '이 시점 사용'을 눌러야 들어갑니다.</div>
          <div class="midMsg"></div>
          <div class="midCands"></div>
        </div>
      </div>` : ""}
      <div class="card">
        <h2>완성본 구성</h2>
        <div class="compose"></div>
        ${bc ? `<label class="row check introRow"><input type="checkbox" class="useIntro"> 인트로 넣기 <span class="muted small introName"></span></label>` : ""}
        <div class="row rtop"><span class="label">아웃트로</span><div class="outroPick"></div></div>
        <div class="row out-row">
          <span class="label">저장 폴더</span>
          <span class="path outDir"></span>
          <button class="btn sm btnOutDir">변경…</button>
        </div>
        <label class="row check"><input type="checkbox" class="chkGpu"> 빠른 처리(그래픽카드 사용)
          <span class="muted small gpuNote"></span></label>
        <div class="msgs checkMsg"></div>
        <div class="actions">
          <button class="btn primary big btnStart">완성본 만들기</button>
        </div>
      </div>
    </div>
  </div>`;
}

function makeWS(mode) {
  const root = $(`#tab-${mode}`);
  root.innerHTML = wsHTML(mode);
  const w = { mode, root, bc: mode === "broadcast", source: null, clips: [], sel: 0, outroOff: [],
              useIntro: true, useMid: false, url: "", subFile: "", title: "", lines: [], cands: [] };
  W[mode] = w;
  const q = (s) => $(s, root);
  w.player = q(".player");

  // 원본
  q(".btnSource").addEventListener("click", async () => {
    const r = await withBusy("원본 정보를 읽는 중…", () => call("pick_source"));
    if (r.ok && !r.cancelled) { showSource(w, r); saveDraft(w); }
  });
  const upd = () => { q(".now").textContent = fmtTc(w.player.currentTime, 2); };
  w.updateNow = upd;
  w.player.addEventListener("timeupdate", upd);
  w.player.addEventListener("seeked", upd);
  (function loop() { if (!w.player.paused) upd(); requestAnimationFrame(loop); })();
  $$("[data-seek]", root).forEach((b) => b.addEventListener("click", () => {
    w.player.currentTime = Math.max(0, w.player.currentTime + Number(b.dataset.seek)); upd();
  }));
  $$("[data-set]", root).forEach((b) => b.addEventListener("click", () => {
    const key = b.dataset.set;
    if (!w.clips.length) addClip(w);
    if (key === "midroll") {
      if (w.sel !== 0) { toast("중간광고는 1부(첫 구간)에만 넣습니다.", true); return; }
      w.useMid = true;
    }
    w.clips[w.sel][key] = fmtTc(w.player.currentTime, 2);
    renderClips(w); saveDraft(w);
  }));

  // 목록
  q(".btnAddClip").addEventListener("click", () => { addClip(w); renderClips(w); saveDraft(w); });
  const rows = q(".clipRows");
  rows.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.dataset.k == null) return;
    w.clips[+t.dataset.i][t.dataset.k] = t.value;
    if (t.classList.contains("tc")) t.classList.toggle("bad", !!t.value && isNaN(parseTc(t.value)));
    refreshLens(w);
    saveDraft(w);
  });
  rows.addEventListener("change", (ev) => tidyTc(ev.target, (v) => { w.clips[+ev.target.dataset.i][ev.target.dataset.k] = v; saveDraft(w); refreshLens(w); }));
  rows.addEventListener("click", (ev) => {
    const t = ev.target;
    if (t.dataset.del != null) {
      w.clips.splice(+t.dataset.del, 1);
      w.sel = Math.min(w.sel, Math.max(0, w.clips.length - 1));
      renderClips(w); saveDraft(w); return;
    }
    if (t.dataset.go) {
      const [i, k] = t.dataset.go.split(":");
      seek(w, parseTc(w.clips[+i][k]));
    }
    const row = t.closest("tr[data-row]");
    if (row && +row.dataset.row !== w.sel) { w.sel = +row.dataset.row; markSel(w); }
  });

  // 구성
  q(".outroPick").addEventListener("change", (e) => {
    const id = e.target.dataset.outro;
    if (!id) return;
    w.outroOff = w.outroOff.filter((x) => x !== id);
    if (!e.target.checked) w.outroOff.push(id);
    renderCompose(w); saveDraft(w);
  });
  q(".btnOutDir").addEventListener("click", pickOut);
  q(".chkGpu").addEventListener("change", (e) => setGpu(e.target.checked));
  q(".btnStart").addEventListener("click", () => startJob(w));

  if (w.bc) initBroadcast(w, q);
  return w;
}

function seek(w, v) {
  if (!isNaN(v) && w.source) { w.player.currentTime = v; w.updateNow(); }
}
function tidyTc(t, set) {  // "1:2:3" → "01:02:03.00" 로 정리
  if (!t.classList.contains("tc") || !t.value) return;
  const v = parseTc(t.value);
  if (!isNaN(v)) { t.value = fmtTc(v, 2); set(t.value); }
}

function showSource(w, src) {
  w.source = src;
  const q = (s) => $(s, w.root);
  q(".srcEmpty").classList.toggle("hidden", !!src);
  q(".srcBox").classList.toggle("hidden", !src);
  if (!src) return;
  q(".src-name").textContent = src.name;
  q(".src-info").textContent = `${src.summary} · 길이 ${fmtTc(src.duration, 0)}`;
  if (w.player.dataset.path !== src.path) { w.player.src = src.url; w.player.dataset.path = src.path; }
  renderClips(w);
}

function addClip(w) {
  const n = w.clips.length + 1;
  w.clips.push(w.bc ? { name: `클립${n}_${n}부`, start: "", end: "", midroll: "", note: "" }
                    : { name: `클립${n}`, start: "", end: "", hl_start: "", hl_end: "" });
  w.sel = w.clips.length - 1;
}

function tcCell(w, i, key) {
  const v = w.clips[i][key] || "";
  const bad = v && isNaN(parseTc(v));
  return `<div class="tcwrap"><input type="text" class="tc ${bad ? "bad" : ""}" data-i="${i}" data-k="${key}" value="${esc(v)}" placeholder="00:00:00">` +
    `<button class="go" title="이 위치로 이동" data-go="${i}:${key}">▶</button></div>`;
}
function renderClips(w) {
  const rows = w.clips.map((c, i) => {
    const len = lenOf(c.start, c.end);
    let sub;
    if (w.bc) {
      sub = c.note || c.guests?.length
        ? `<div class="subline">${c.guests?.length ? `게스트: ${esc(c.guests.join(", "))}` : ""}${c.note ? ` <span class="warn">· ${esc(c.note)}</span>` : ""}</div>` : "";
    } else {
      const hl = lenOf(c.hl_start, c.hl_end);
      sub = `<div class="subline hlrow"><span class="hl-tag">하이라이트</span>${tcCell(w, i, "hl_start")}<span class="muted">~</span>${tcCell(w, i, "hl_end")}
              <span class="len hlLen">${isFinite(hl) ? hl.toFixed(1) + "초" : ""}</span></div>`;
    }
    return `<tr class="${i === w.sel ? "sel" : ""} main-row" data-row="${i}">
      <td><input type="radio" name="sel-${w.mode}" ${i === w.sel ? "checked" : ""} data-sel="${i}" title="현재 위치 버튼이 이 줄에 적용됩니다"></td>
      <td>${i + 1}</td>
      <td><input type="text" data-i="${i}" data-k="name" value="${esc(c.name)}"></td>
      <td>${tcCell(w, i, "start")}</td>
      <td>${tcCell(w, i, "end")}</td>
      <td class="len mainLen">${isFinite(len) ? fmtTc(len, 0) : ""}</td>
      <td><button class="btn sm icon danger" data-del="${i}" title="삭제">✕</button></td></tr>
      ${sub ? `<tr class="${i === w.sel ? "sel" : ""} sub-row" data-row="${i}"><td></td><td></td><td colspan="5">${sub}</td></tr>` : ""}`;
  });
  $(".clipRows", w.root).innerHTML = rows.join("") ||
    `<tr><td colspan="7" class="muted" style="padding:16px;text-align:center">${w.bc ? "자막을 받아 분석하거나 구간을 추가하세요." : "클립을 추가하세요."}</td></tr>`;
  markSel(w);
  if (w.bc) renderMid(w);
  renderCompose(w);
}
function refreshLens(w) {
  $$("tr.main-row", w.root).forEach((r) => {
    const c = w.clips[+r.dataset.row]; if (!c) return;
    const len = lenOf(c.start, c.end);
    r.querySelector(".mainLen").textContent = isFinite(len) ? fmtTc(len, 0) : "";
  });
  $$(".hlLen", w.root).forEach((el) => {
    const c = w.clips[+el.closest("tr").dataset.row]; if (!c) return;
    const hl = lenOf(c.hl_start, c.hl_end);
    el.textContent = isFinite(hl) ? hl.toFixed(1) + "초" : "";
  });
  renderCompose(w);
}
function markSel(w) {
  $$(".clipRows tr[data-row]", w.root).forEach((r) => r.classList.toggle("sel", +r.dataset.row === w.sel));
  $$(".clipRows input[type=radio]", w.root).forEach((r) => (r.checked = +r.dataset.sel === w.sel));
  $(".selLabel", w.root).textContent = w.clips.length ? `${w.sel + 1}번 ${w.bc ? "구간" : "클립"}` : `새 ${w.bc ? "구간" : "클립"}`;
  const m = $(".setMid", w.root);
  if (m) m.disabled = w.sel !== 0 || !S.library.midroll;
}

let draftTimers = {};
function saveDraft(w) {
  clearTimeout(draftTimers[w.mode]);
  draftTimers[w.mode] = setTimeout(() => {
    const d = { source: w.source?.path || "", clips: w.clips, outro_off: w.outroOff };
    if (w.bc) Object.assign(d, { url: w.url, sub_file: w.subFile, title: w.title, use_intro: w.useIntro, use_mid: w.useMid });
    call("save_draft", d, w.mode);
  }, 600);
}

// ---------- 완성본 구성 ----------
function outroIds(w) { return S.library.outros.filter((o) => !w.outroOff.includes(o.id)).map((o) => o.id); }
function renderCompose(w) {
  const L = S.library, chips = [];
  if (w.bc) {
    if (L.intro && w.useIntro) chips.push(`<span class="chip">인트로</span>`);
    chips.push(`<span class="chip main">본 영상</span>`);
    if (w.useMid && L.midroll) chips.push(`<span class="chip ad">중간광고 (1부만)</span>`, `<span class="chip main">본 영상</span>`);
  } else {
    const anyHl = w.clips.some((c) => isFinite(lenOf(c.hl_start, c.hl_end)));
    if (anyHl) chips.push(`<span class="chip hl">하이라이트</span>`);
    chips.push(`<span class="chip main">본 영상</span>`);
  }
  L.outros.forEach((o, i) => { if (!w.outroOff.includes(o.id)) chips.push(`<span class="chip">아웃트로${i + 1}</span>`); });
  $(".compose", w.root).innerHTML = chips.join('<span class="arrow">→</span>');
  $(".outroPick", w.root).innerHTML = L.outros.length
    ? L.outros.map((o, i) => `<label class="check pick"><input type="checkbox" data-outro="${o.id}" ${w.outroOff.includes(o.id) ? "" : "checked"}>
        아웃트로${i + 1} <span class="muted small">${esc(o.name)} · ${fmtTc(o.duration, 1)}</span></label>`).join("")
    : `<span class="muted small">등록된 아웃트로 없음 — 소재 관리에서 등록하세요.</span>`;
  if (w.bc) {
    const ir = $(".introRow", w.root);
    $(".useIntro", w.root).checked = w.useIntro && !!L.intro;
    $(".useIntro", w.root).disabled = !L.intro;
    $(".introName", w.root).textContent = L.intro ? `${L.intro.name} · ${fmtTc(L.intro.duration, 1)}` : "— 소재 관리에 인트로가 없습니다";
    ir.classList.toggle("off", !L.intro);
  }
}

// ---------- 방송 분할하기 ----------
function initBroadcast(w, q) {
  q(".ytUrl").addEventListener("input", (e) => { w.url = e.target.value.trim(); saveDraft(w); });
  q(".btnAnalyze").addEventListener("click", async () => {
    if (!w.url) { toast("유튜브 링크를 넣어 주세요.", true); return; }
    if (!await confirmReplace(w)) return;
    const r = await call("bc_analyze", w.url, w.source?.path || "");
    if (r.ok) pollBc(w);
  });
  q(".btnSubFile").addEventListener("click", async () => {
    if (!await confirmReplace(w)) return;
    const r = await call("bc_pick_subtitle", w.source?.path || "");
    if (r.ok && !r.cancelled) pollBc(w);
  });
  q(".useIntro").addEventListener("change", (e) => { w.useIntro = e.target.checked; renderCompose(w); saveDraft(w); });
  q(".useMid").addEventListener("change", (e) => {
    if (e.target.checked && !S.library.midroll) {
      e.target.checked = false; toast("소재 관리에서 중간광고 영상을 먼저 등록해 주세요.", true); return;
    }
    w.useMid = e.target.checked; renderMid(w); renderCompose(w); saveDraft(w);
  });
  const midTc = q(".midTc");
  midTc.addEventListener("input", () => {
    if (!w.clips.length) addClip(w);
    w.clips[0].midroll = midTc.value; midTc.classList.toggle("bad", !!midTc.value && isNaN(parseTc(midTc.value)));
    saveDraft(w);
  });
  midTc.addEventListener("change", () => tidyTc(midTc, (v) => { w.clips[0].midroll = v; saveDraft(w); }));
  q(".midGo").addEventListener("click", () => seek(w, parseTc(midTc.value)));
  q(".midCheck").addEventListener("click", async () => {
    if (!midTc.value) { toast("광고 시점을 먼저 넣어 주세요.", true); return; }
    const r = await withBusy("광고 시점 주변 소리를 확인하는 중…", () => call("bc_check_midroll", w.source?.path || "", midTc.value));
    if (!r.ok) return;
    const c = r.check;
    q(".midMsg").innerHTML = `<div class="cand ${c.ok ? "" : "warnbox"}"><div><b>${esc(c.cut_tc)}</b> · ${esc(c.verdict)}</div>
      <div class="small">직전: ${esc(c.question_end)}</div><div class="small">직후: ${esc(c.answer_start)}</div>
      ${c.suggest_tc ? `<button class="btn sm" data-use="${esc(c.suggest_tc)}">가까운 틈 ${esc(c.suggest_tc)} 사용</button>` : ""}</div>`;
  });
  q(".midFind").addEventListener("click", async () => {
    const c0 = w.clips[0];
    if (!c0) { toast("먼저 1부 구간이 있어야 합니다.", true); return; }
    const r = await withBusy("1부 끝부분에서 앵커 최종 질문을 찾고 소리를 확인하는 중… (수십 초 걸릴 수 있습니다)",
      () => call("bc_midroll", w.source?.path || "", c0.start, c0.end));
    if (!r.ok) return;
    w.cands = r.candidates;
    renderCands(w);
  });
  const midArea = q(".midBox");
  midArea.addEventListener("click", (e) => {
    const d = e.target.dataset;
    if (d.use) {
      if (!w.clips.length) addClip(w);
      w.clips[0].midroll = d.use; midTc.value = d.use; midTc.classList.remove("bad");
      renderCands(w); saveDraft(w); toast(`1부 중간광고를 ${d.use} 에 넣습니다.`);
    }
    if (d.listen) { const t = parseTc(d.listen); seek(w, Math.max(0, t - 8)); w.player.play(); }
  });
  // 대본
  q(".scriptFind").addEventListener("input", () => renderScript(w));
  q(".scriptNow").addEventListener("click", () => {
    q(".scriptFind").value = ""; renderScript(w);
    const t = w.player.currentTime;
    const el = $$(".ln", w.root).reverse().find((x) => +x.dataset.t <= t);
    if (el) { el.scrollIntoView({ block: "center" }); el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 1200); }
  });
  q(".script").addEventListener("click", (e) => {
    const ln = e.target.closest(".ln");
    if (ln) { seek(w, +ln.dataset.t); }
  });
}
async function confirmReplace(w) {
  if (!w.clips.some((c) => c.start || c.end)) return true;
  return ask("지금 목록의 구간이 분석 결과로 바뀝니다.", "다시 분석할까요?", "분석");
}
let bcTimer;
function pollBc(w) {
  const st = $(".bcStatus", w.root);
  $(".btnAnalyze", w.root).disabled = $(".btnSubFile", w.root).disabled = true;
  clearInterval(bcTimer);
  bcTimer = setInterval(async () => {
    const r = await call_quiet("bc_status");
    if (!r || !r.ok) return;
    const b = r.bc;
    if (b.state === "running") { st.innerHTML = `<span class="spin-sm"></span> ${esc(b.step)}`; return; }
    clearInterval(bcTimer);
    $(".btnAnalyze", w.root).disabled = $(".btnSubFile", w.root).disabled = false;
    if (b.state === "error") { st.innerHTML = `<span class="errtxt">${esc(b.error)}</span>`; return; }
    if (b.state !== "done") return;
    w.subFile = b.sub_file; w.title = b.info?.title || "";
    w.clips = b.parts.map((p) => ({ name: p.name, start: p.start, end: p.end, midroll: "", note: p.note, guests: p.guests }));
    w.sel = 0; w.cands = [];
    if (w.clips[0]) w.clips[0].midroll = "";
    st.innerHTML = b.parts.length
      ? `<span class="oktxt">${esc(w.title)} — ${b.parts.length}개 부를 찾았습니다.</span>${w.source ? "" : " (원본 없이 분석해 경계가 1~2초 어긋날 수 있습니다)"}`
      : `<span class="errtxt">'○부 시작하겠습니다' 신호를 찾지 못했습니다. 대본을 보고 구간을 직접 추가해 주세요.</span>`;
    renderClips(w); saveDraft(w);
    await loadLines(w);
  }, 600);
}
async function loadLines(w) {
  const r = await call("bc_lines");
  if (!r.ok) return;
  w.lines = r.lines;
  $(".lineCount", w.root).textContent = w.title ? `${w.title} · ${w.lines.length}줄` : `${w.lines.length}줄`;
  renderScript(w);
}
function renderScript(w) {
  const box = $(".script", w.root);
  if (!w.lines.length) return;
  const f = $(".scriptFind", w.root).value.trim();
  const list = f ? w.lines.filter((l) => l.text.includes(f)) : w.lines;
  const mark = (t) => f ? esc(t).split(esc(f)).join(`<mark>${esc(f)}</mark>`) : esc(t);
  box.innerHTML = list.length
    ? list.map((l) => `<div class="ln" data-t="${l.t}"><span class="t">${fmtTc(l.t, 0)}</span><span class="x">${l.turn ? "» " : ""}${mark(l.text)}</span></div>`).join("")
    : `<div class="muted small" style="padding:10px">'${esc(f)}' 이(가) 들어간 줄이 없습니다.</div>`;
}
function renderMid(w) {
  const q = (s) => $(s, w.root);
  const can = !!S.library.midroll;
  if (!can) w.useMid = false;
  q(".useMid").checked = w.useMid;
  q(".midNone").textContent = can ? "넣지 않습니다. 넣으려면 '넣기'를 선택하세요." : "소재 관리에 중간광고 영상이 없습니다.";
  q(".midNone").classList.toggle("hidden", w.useMid);
  q(".midBox").classList.toggle("hidden", !w.useMid);
  q(".midTc").value = w.clips[0]?.midroll || "";
  markSel(w);
}
function renderCands(w) {
  const cur = w.clips[0]?.midroll;
  $(".midCands", w.root).innerHTML = w.cands.length ? w.cands.map((c, i) => `
    <div class="cand ${c.ok ? "" : "warnbox"} ${c.cut_tc && c.cut_tc === cur ? "chosen" : ""}">
      <div><b>후보 ${i + 1}</b> · <b>${esc(c.cut_tc || "—")}</b> · ${esc(c.role)} · <span class="${c.ok ? "oktxt" : "warn"}">${esc(c.verdict)}</span></div>
      <div class="small">질문 끝: …${esc(String(c.question_end).slice(-90))}</div>
      <div class="small">답변 시작: ${esc(String(c.answer_start).slice(0, 90))}…</div>
      ${c.cut_tc ? `<div class="cand-btns"><button class="btn sm" data-listen="${c.cut_tc}">들어보기(8초 전부터)</button>
        <button class="btn sm primary-ghost" data-use="${c.cut_tc}">${c.cut_tc === cur ? "✓ 사용 중" : "이 시점 사용"}</button></div>` : ""}
    </div>`).join("")
    : `<div class="muted small" style="margin-top:8px">후보를 찾지 못했습니다. 대본과 영상을 보고 직접 정해 주세요.</div>`;
}

// ---------- 저장 폴더 / 그래픽카드 ----------
function showSettings() {
  $$(".outDir").forEach((e) => (e.textContent = S.settings.output_dir));
  $$(".chkGpu").forEach((e) => (e.checked = !!S.settings.use_gpu));
}
async function pickOut() {
  const r = await call("pick_output_dir");
  if (r.ok && !r.cancelled) { S.settings = r.settings; showSettings(); }
}
$$("#tab-settings .btnOutDir").forEach((b) => b.addEventListener("click", pickOut));
async function setGpu(on) {
  const r = await call("set_setting", "use_gpu", on);
  if (r.ok) { S.settings = r.settings; showSettings(); }
}
$("#btnDataDir").addEventListener("click", () => call("open_path", $("#dataDir").textContent));

// ---------- 작업 ----------
function spec(w) {
  const base = { mode: w.mode, source: w.source?.path || "", output_dir: S.settings.output_dir,
                 use_gpu: !!S.settings.use_gpu, outro_ids: outroIds(w) };
  if (w.bc) {
    return { ...base, use_intro: w.useIntro && !!S.library.intro,
             clips: w.clips.map((c, i) => ({ name: c.name, start: c.start, end: c.end,
                                             midroll: i === 0 && w.useMid ? c.midroll : "" })) };
  }
  return { ...base, clips: w.clips.map((c) => ({ name: c.name, start: c.start, end: c.end,
                                                 hl_start: c.hl_start, hl_end: c.hl_end })) };
}
function showMsgs(w, errors = [], notes = []) {
  $(".checkMsg", w.root).innerHTML = errors.map((e) => `<div class="err">${esc(e)}</div>`).join("") +
    notes.map((n) => `<div class="note">${esc(n)}</div>`).join("");
}
async function startJob(w) {
  w.player.pause();
  if (w.bc && w.useMid && !(w.clips[0]?.midroll)) {
    showMsgs(w, ["1부 중간광고 시점을 정하거나, '넣기' 선택을 해제해 주세요."]); return;
  }
  const r = await withBusy("작업 내용을 확인하는 중…", () => call("start_job", spec(w)));
  showMsgs(w, r.errors || [], r.notes || []);
  if (!r.ok) return;
  setRunning(true);
  $("#jobCard").classList.remove("hidden");
  $("#jobCard").scrollIntoView({ behavior: "smooth" });
  poll();
}
$("#btnCancel").addEventListener("click", async () => {
  if (!await ask("만들던 완성본 파일은 지워집니다.\n이미 끝난 클립은 남습니다.", "작업을 취소할까요?", "작업 취소")) return;
  await call("cancel_job");
});
$("#btnOpenOut").addEventListener("click", () => S.job && call("open_path", S.job.output_dir));

function setRunning(on) {
  $$(".btnStart, .btnSource").forEach((b) => (b.disabled = on));
  $("#btnCancel").classList.toggle("hidden", !on);
  $("#btnOpenOut").classList.toggle("hidden", on);
  $$("#tab-assets .btn").forEach((b) => (b.disabled = on));
}
function poll() {
  clearInterval(S.polling);
  S.polling = setInterval(async () => {
    const r = await call("job_status");
    if (!r.ok) return;
    renderJob(r.job);
    if (r.job.status !== "running") { clearInterval(S.polling); setRunning(false); renderAssets(); }
  }, 700);
}
function renderJob(j) {
  S.job = j;
  const pct = Math.round(j.progress * 1000) / 10;
  $("#bar").style.width = pct + "%";
  const pr = $("#jobProg");
  pr.classList.toggle("done", j.status === "done");
  pr.classList.toggle("fail", j.status === "error" || j.status === "cancelled");
  const kind = j.mode === "broadcast" ? "방송 분할 " : j.mode === "clip" ? "클립 " : "";
  const titles = { running: kind + "완성본 만드는 중", done: kind + "완성", error: "일부 실패", cancelled: "취소됨" };
  $("#jobTitle").textContent = titles[j.status] || "";
  if (j.status === "running") {
    $("#jobLine").textContent = `${j.clip_index}/${j.clip_count} · ${j.clip_name} · ${Math.round(j.clip_progress * 100)}%  (전체 ${pct}%)`;
    const left = j.progress > 0.02 ? j.elapsed / j.progress * (1 - j.progress) : NaN;
    $("#jobTime").textContent = `경과 ${fmtDur(j.elapsed)}` + (isFinite(left) ? ` · 남은 시간 약 ${fmtDur(left)}` : "");
  } else {
    $("#jobLine").textContent = j.status === "done" ? `${j.results.length}편 완성` : "";
    $("#jobTime").textContent = j.elapsed ? `걸린 시간 ${fmtDur(j.elapsed)}` : "";
  }
  $("#results").innerHTML = j.results.map((x) => `
    <div class="result">
      <span class="st ${x.status === "ok" ? "ok" : "bad"}">${x.status === "ok" ? "✓" : "!"}</span>
      <div style="flex:1;min-width:0">
        <div><span class="nm">${esc(x.file.split("\\").pop())}</span>
          <span class="muted small">원본 ${esc(x.start)} ~ ${esc(x.end)}${x.highlight ? " · 하이라이트 " + esc(x.highlight) : ""}${x.midroll ? " · 중간광고 " + esc(x.midroll) : ""}
          ${x.duration ? " · 완성본 " + fmtTc(x.duration, 1) : ""}</span></div>
        ${x.message ? `<div class="small" style="color:var(--danger)">${esc(x.message)}</div>` : ""}
        ${x.joins?.length ? `<div class="joins">연결 지점: ${esc(x.joins.join(" | "))}</div>` : ""}
      </div>
      ${x.status === "ok" || x.duration ? `<button class="btn sm" data-reveal="${esc(x.file)}">파일 위치</button>` : ""}
    </div>`).join("");
  const log = $("#log"), atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 4;
  log.textContent = j.log.join("\n");
  if (atEnd) log.scrollTop = log.scrollHeight;
}
$("#results").addEventListener("click", (e) => {
  const f = e.target.dataset.reveal;
  if (f) call("open_path", f, true);
});

// ---------- 소재 관리 ----------
function assetCard(it, opts = {}) {
  return `<div class="asset">
    ${opts.order ? `<div class="ord"><button class="btn sm icon" data-move="${it.id}:-1" ${opts.first ? "disabled" : ""}>▲</button>
      <button class="btn sm icon" data-move="${it.id}:1" ${opts.last ? "disabled" : ""}>▼</button></div>` : ""}
    <div class="info">
      <div class="nm" title="${esc(it.name)}">${opts.label ? `<b>${esc(opts.label)}</b> · ` : ""}${esc(it.name)}</div>
      <div class="muted small">${esc(it.summary)} · ${fmtTc(it.duration, 1)} · 등록 ${esc(it.added || "")}</div>
      ${it.issues?.length ? `<div class="issues">참고: ${esc(it.issues.join(", "))} (자르지 않고 그대로 사용)</div>` : ""}
    </div>
    <div class="btns">
      <button class="btn sm" data-preview="${it.id}">미리보기</button>
      <button class="btn sm" data-replace="${it.id}">교체</button>
      <button class="btn sm danger" data-remove="${it.id}">삭제</button>
    </div></div>`;
}
function emptySlot(slot, label) {
  return `<div class="empty">${label} 없음 <div style="margin-top:8px"><button class="btn" data-add="${slot}">파일 선택해 등록…</button></div></div>`;
}
function renderAssets() {
  const L = S.library;
  $("#slot-intro").innerHTML = L.intro ? assetCard(L.intro) : emptySlot("intro", "인트로");
  $("#slot-midroll").innerHTML = L.midroll ? assetCard(L.midroll) : emptySlot("midroll", "중간광고");
  $("#slot-outros").innerHTML = L.outros.length
    ? L.outros.map((o, i) => assetCard(o, { order: true, label: `아웃트로${i + 1}`, first: i === 0, last: i === L.outros.length - 1 })).join("")
    : `<div class="empty" style="margin-top:8px">아웃트로 없음</div>`;
  Object.values(W).forEach((w) => { renderCompose(w); if (w.bc) renderMid(w); else markSel(w); });
  if (S.job && S.job.status === "running") setRunning(true);
}
async function libCall(text, name, ...args) {
  const r = text ? await withBusy(text, () => call(name, ...args)) : await call(name, ...args);
  if (r.ok && r.library) { S.library = r.library; renderAssets(); }
  return r;
}
$("#btnAddOutro").addEventListener("click", () => libCall("소재를 등록하는 중… (복사·점검, 큰 파일은 시간이 걸립니다)", "asset_add", "outros"));
$("#tab-assets").addEventListener("click", async (e) => {
  const d = e.target.dataset;
  if (d.add) return libCall("소재를 등록하는 중… (복사·점검, 큰 파일은 시간이 걸립니다)", "asset_add", d.add);
  if (d.replace) return libCall("소재를 교체하는 중…", "asset_replace", d.replace);
  if (d.remove) {
    if (!await ask("프로그램에 보관된 사본만 지워지고,\n처음 선택했던 원래 파일은 그대로 남습니다.", "이 소재를 삭제할까요?", "삭제")) return;
    return libCall("", "asset_remove", d.remove);
  }
  if (d.move) { const [id, delta] = d.move.split(":"); return libCall("", "asset_move", id, +delta); }
  if (d.preview) {
    const r = await call("asset_url", d.preview);
    if (r.ok) {
      $("#modalTitle").textContent = r.name;
      $("#modalVideo").src = r.url; $("#modal").classList.remove("hidden"); $("#modalVideo").play();
    }
  }
});
function closeModal() { const v = $("#modalVideo"); v.pause(); v.removeAttribute("src"); v.load(); $("#modal").classList.add("hidden"); }
$("#modalClose").addEventListener("click", closeModal);
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

// ---------- 업데이트 ----------
// 작업 중에는 업데이트 알림만 보이고 설치는 막음(파이썬 쪽에서도 막음).
let updPoll;
function jobRunning() { return S.job && S.job.status === "running"; }
async function checkUpdate(manual) {
  const r = manual ? await withBusy("새 버전 확인 중…", () => call("check_update")) : await call_quiet("check_update");
  if (!r || !r.ok) { if (manual) $("#updMsg").textContent = ""; return; }
  const u = r.update;
  if (u.available) {
    $("#updText").textContent = `새 버전 ${u.latest} 이(가) 있습니다 (지금 ${u.current}).` +
      (r.installed ? "" : " — 개발용 실행이라 설치하지 않습니다.");
    $("#btnUpdNow").classList.toggle("hidden", !r.installed);
    $("#updBar").classList.remove("hidden");
    if (manual) $("#updMsg").textContent = `새 버전 ${u.latest} 있음`;
  } else if (manual) {
    $("#updMsg").textContent = u.latest ? `최신 버전입니다 (${u.current}).` : "아직 배포된 버전이 없습니다.";
  }
}
$("#btnCheckUpd").addEventListener("click", () => checkUpdate(true));
$("#btnUpdLater").addEventListener("click", () => $("#updBar").classList.add("hidden"));
$("#chkAutoUpd").addEventListener("change", async (e) => {
  const r = await call("set_setting", "auto_update_check", e.target.checked);
  if (r.ok) S.settings = r.settings;
});
$("#btnUpdNow").addEventListener("click", async () => {
  if (jobRunning()) { toast("완성본을 만드는 중에는 업데이트할 수 없습니다.", true); return; }
  if (!await ask("설치하는 동안 프로그램이 잠시 닫혔다가 다시 켜집니다.\n등록한 소재와 설정은 그대로 유지됩니다.", "새 버전으로 업데이트할까요?", "업데이트")) return;
  const r = await call("start_update");
  if (!r.ok) return;
  $("#btnUpdNow").disabled = true; $("#btnUpdLater").classList.add("hidden");
  $$(".btnStart").forEach((b) => (b.disabled = true));
  $("#updProg").classList.remove("hidden");
  clearInterval(updPoll);
  updPoll = setInterval(async () => {
    const s = await call_quiet("update_status");
    if (!s || !s.ok) return;
    const u = s.upd;
    $("#updBarFill").style.width = Math.round((u.progress || 0) * 100) + "%";
    if (u.state === "downloading") $("#updText").textContent = `새 버전 ${u.latest} 받는 중… ${Math.round((u.progress || 0) * 100)}%`;
    if (u.state === "installing") $("#updText").textContent = "설치를 시작합니다. 프로그램이 곧 닫혔다가 다시 켜집니다.";
    if (u.state === "error") {
      clearInterval(updPoll);
      $("#updText").textContent = u.error; $("#btnUpdNow").disabled = false;
      $("#btnUpdLater").classList.remove("hidden"); $("#updProg").classList.add("hidden");
      $$(".btnStart").forEach((b) => (b.disabled = jobRunning()));
    }
  }, 500);
});

// ---------- 시작 ----------
async function restore(w, d) {
  if (!d) return;
  if (Array.isArray(d.clips)) w.clips = d.clips;
  if (Array.isArray(d.outro_off)) w.outroOff = d.outro_off;
  if (w.bc) {
    w.url = d.url || ""; w.subFile = d.sub_file || ""; w.title = d.title || "";
    w.useIntro = d.use_intro !== false; w.useMid = !!d.use_mid;
    $(".ytUrl", w.root).value = w.url;
  }
  if (d.source) {
    const s = await call_quiet("load_source", d.source);
    if (s && s.ok) showSource(w, s);
  }
  if (w.bc && w.subFile) {
    const r = await call_quiet("bc_open_subtitle", w.subFile);
    if (r && r.ok) { await loadLines(w); $(".bcStatus", w.root).textContent = "이전에 받은 자막을 불러왔습니다."; }
  }
}
async function boot() {
  makeWS("clip"); makeWS("broadcast");
  const r = await call("init");
  if (!r.ok) return;
  S.settings = r.settings; S.library = r.library; S.version = r.version;
  $("#ver").textContent = "v" + r.version; $("#ver2").textContent = r.version;
  $("#dataDir").textContent = r.data_dir;
  showSettings();
  // 0.1.x 의 마지막 작업(원본·클립 목록)은 클립 만들기로 이어감
  await restore(W.clip, r.settings.draft);
  await restore(W.broadcast, r.settings.draft_broadcast);
  if (!W.clip.clips.length) addClip(W.clip);
  W.clip.sel = W.broadcast.sel = 0;
  renderClips(W.clip); renderClips(W.broadcast);
  renderAssets();
  const st = await call("job_status");  // 화면을 새로 고쳤을 때 진행 중 작업 이어 보기
  if (st.ok && st.job.status !== "idle") { $("#jobCard").classList.remove("hidden"); renderJob(st.job); }
  if (st.ok && st.job.status === "running") { setRunning(true); poll(); }
  $("#chkAutoUpd").checked = r.settings.auto_update_check !== false;
  if (r.settings.auto_update_check !== false) checkUpdate(false);
  const g = await call("detect_gpu");
  const gname = g.ok && g.gpu ? g.gpu : null;
  $("#gpuName").textContent = gname ? `${gname} 사용 가능 ("빠른 처리" 선택 시)` : "사용 가능한 그래픽카드 인코더 없음 (CPU로 처리)";
  $$(".gpuNote").forEach((e) => (e.textContent = gname ? `— ${gname}` : "— 이 PC에서는 사용할 수 없어 CPU로 처리"));
}
if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);
