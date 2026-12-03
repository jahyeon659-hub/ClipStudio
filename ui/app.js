"use strict";
/* ClipStudio 화면. 파이썬 쪽(app.py Api)은 window.pywebview.api 로 호출. */

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const S = {
  settings: {}, library: { intro: null, midroll: null, outros: [] },
  source: null, clips: [], sel: 0, job: null, polling: null, version: "",
};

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

// ---------- 탭 ----------
$$(".tab").forEach((b) => b.addEventListener("click", () => {
  $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
  if (b.dataset.tab !== "make") $("#player").pause();
}));

// ---------- 원본 ----------
function showSource(src) {
  S.source = src;
  $("#srcEmpty").classList.toggle("hidden", !!src);
  $("#srcBox").classList.toggle("hidden", !src);
  if (!src) return;
  $("#srcName").textContent = src.name;
  $("#srcInfo").textContent = `${src.summary} · 길이 ${fmtTc(src.duration, 0)}`;
  const v = $("#player");
  if (v.dataset.path !== src.path) { v.src = src.url; v.dataset.path = src.path; }
  renderClips();
}
$("#btnSource").addEventListener("click", async () => {
  const r = await withBusy("원본 정보를 읽는 중…", () => call("pick_source"));
  if (r.ok && !r.cancelled) { showSource(r); saveDraft(); }
});

const player = $("#player");
function updateNow() { $("#nowTime").textContent = fmtTc(player.currentTime, 2); }
player.addEventListener("timeupdate", updateNow);
player.addEventListener("seeked", updateNow);
(function loop() { if (!player.paused) updateNow(); requestAnimationFrame(loop); })();
$$("[data-seek]").forEach((b) => b.addEventListener("click", () => {
  player.currentTime = Math.max(0, player.currentTime + Number(b.dataset.seek)); updateNow();
}));
$$("[data-set]").forEach((b) => b.addEventListener("click", () => {
  const key = b.dataset.set;
  if (!S.clips.length) addClip();
  if (key === "midroll" && S.sel !== 0) { toast("중간광고는 클립 1에만 넣습니다.", true); return; }
  S.clips[S.sel][key] = fmtTc(player.currentTime, 2);
  renderClips(); saveDraft();
}));

// ---------- 클립 목록 ----------
function addClip() {
  S.clips.push({ name: `클립${S.clips.length + 1}`, start: "", end: "", midroll: "" });
  S.sel = S.clips.length - 1;
}
$("#btnAddClip").addEventListener("click", () => { addClip(); renderClips(); saveDraft(); });

function tcCell(i, key, cls = "") {
  const v = S.clips[i][key] || "";
  const bad = v && isNaN(parseTc(v));
  return `<div class="tcwrap"><input type="text" class="tc ${bad ? "bad" : ""} ${cls}" data-i="${i}" data-k="${key}" value="${esc(v)}" placeholder="00:00:00">` +
    `<button class="go" title="이 위치로 이동" data-go="${i}:${key}">▶</button></div>`;
}
function renderClips() {
  const rows = S.clips.map((c, i) => {
    const s = parseTc(c.start), e = parseTc(c.end);
    const len = isFinite(s) && isFinite(e) && e > s ? fmtTc(e - s, 0) : "";
    return `<tr class="${i === S.sel ? "sel" : ""}" data-row="${i}">
      <td><input type="radio" name="sel" ${i === S.sel ? "checked" : ""} data-sel="${i}" title="현재 위치 버튼이 이 클립에 적용됩니다"></td>
      <td>${i + 1}</td>
      <td><input type="text" data-i="${i}" data-k="name" value="${esc(c.name)}"></td>
      <td>${tcCell(i, "start")}</td>
      <td>${tcCell(i, "end")}</td>
      <td class="len">${len}</td>
      <td>${i === 0 ? tcCell(i, "midroll") : '<span class="muted small">—</span>'}</td>
      <td><button class="btn sm icon danger" data-del="${i}" title="삭제">✕</button></td></tr>`;
  });
  $("#clipRows").innerHTML = rows.join("") ||
    `<tr><td colspan="8" class="muted" style="padding:16px;text-align:center">클립을 추가하세요.</td></tr>`;
  $("#selLabel").textContent = S.clips.length ? `${S.sel + 1}번 클립` : "새 클립";
  $("#btnSetMid").disabled = S.sel !== 0;
  renderCompose();
}
$("#clipRows").addEventListener("input", (ev) => {
  const t = ev.target;
  if (t.dataset.k == null) return;
  S.clips[+t.dataset.i][t.dataset.k] = t.value;
  if (t.classList.contains("tc")) t.classList.toggle("bad", !!t.value && isNaN(parseTc(t.value)));
  const row = t.closest("tr"), c = S.clips[+t.dataset.i];
  const s = parseTc(c.start), e = parseTc(c.end);
  row.querySelector(".len").textContent = isFinite(s) && isFinite(e) && e > s ? fmtTc(e - s, 0) : "";
  saveDraft();
});
$("#clipRows").addEventListener("change", (ev) => {
  const t = ev.target;
  if (t.classList.contains("tc") && t.value) {  // "1:2:3" → "01:02:03.00" 로 정리
    const v = parseTc(t.value);
    if (!isNaN(v)) { t.value = fmtTc(v, 2); S.clips[+t.dataset.i][t.dataset.k] = t.value; saveDraft(); }
  }
});
$("#clipRows").addEventListener("click", (ev) => {
  const t = ev.target;
  if (t.dataset.del != null) {
    S.clips.splice(+t.dataset.del, 1);
    S.sel = Math.min(S.sel, Math.max(0, S.clips.length - 1));
    renderClips(); saveDraft(); return;
  }
  if (t.dataset.go) {
    const [i, k] = t.dataset.go.split(":");
    const v = parseTc(S.clips[+i][k]);
    if (!isNaN(v) && S.source) { player.currentTime = v; updateNow(); }
  }
  const row = t.closest("tr[data-row]");
  if (row && +row.dataset.row !== S.sel) {
    S.sel = +row.dataset.row;
    $$("#clipRows tr").forEach((r) => r.classList.toggle("sel", +r.dataset.row === S.sel));
    $$("#clipRows input[type=radio]").forEach((r) => (r.checked = +r.dataset.sel === S.sel));
    $("#selLabel").textContent = `${S.sel + 1}번 클립`;
    $("#btnSetMid").disabled = S.sel !== 0;
  }
});

let draftTimer;
function saveDraft() {
  clearTimeout(draftTimer);
  draftTimer = setTimeout(() => call("save_draft", { source: S.source?.path || "", clips: S.clips }), 600);
}

// ---------- 완성본 구성 ----------
function renderCompose() {
  const L = S.library, chips = [];
  const on = (it) => it && it.enabled;
  if (on(L.intro)) chips.push(`<span class="chip">인트로</span>`);
  const hasMid = on(L.midroll) && S.clips[0] && S.clips[0].midroll;
  chips.push(`<span class="chip main">본 영상</span>`);
  if (hasMid) chips.push(`<span class="chip ad">중간광고 (클립 1)</span>`, `<span class="chip main">본 영상</span>`);
  L.outros.forEach((o, i) => { if (on(o)) chips.push(`<span class="chip">아웃트로${i + 1}</span>`); });
  $("#compose").innerHTML = chips.join('<span class="arrow">→</span>');
}

// ---------- 저장 폴더 / 그래픽카드 ----------
function showSettings() {
  $("#outDir").textContent = S.settings.output_dir;
  $("#setOutDir").textContent = S.settings.output_dir;
  $("#chkGpu").checked = !!S.settings.use_gpu;
}
async function pickOut() {
  const r = await call("pick_output_dir");
  if (r.ok && !r.cancelled) { S.settings = r.settings; showSettings(); }
}
$("#btnOutDir").addEventListener("click", pickOut);
$("#btnOutDir2").addEventListener("click", pickOut);
$("#chkGpu").addEventListener("change", async (e) => {
  const r = await call("set_setting", "use_gpu", e.target.checked);
  if (r.ok) S.settings = r.settings;
});
$("#btnDataDir").addEventListener("click", () => call("open_path", $("#dataDir").textContent));

// ---------- 작업 ----------
function spec() {
  return { source: S.source?.path || "", output_dir: S.settings.output_dir, clips: S.clips,
           use_gpu: !!S.settings.use_gpu };
}
function showMsgs(errors = [], notes = []) {
  $("#checkMsg").innerHTML = errors.map((e) => `<div class="err">${esc(e)}</div>`).join("") +
    notes.map((n) => `<div class="note">${esc(n)}</div>`).join("");
}
$("#btnStart").addEventListener("click", async () => {
  player.pause();
  const r = await withBusy("작업 내용을 확인하는 중…", () => call("start_job", spec()));
  showMsgs(r.errors || [], r.notes || []);
  if (!r.ok) return;
  setRunning(true);
  $("#jobCard").classList.remove("hidden");
  $("#jobCard").scrollIntoView({ behavior: "smooth" });
  poll();
});
$("#btnCancel").addEventListener("click", async () => {
  if (!await ask("만들던 완성본 파일은 지워집니다.\n이미 끝난 클립은 남습니다.", "작업을 취소할까요?", "작업 취소")) return;
  await call("cancel_job");
});
$("#btnOpenOut").addEventListener("click", () => S.job && call("open_path", S.job.output_dir));

function setRunning(on) {
  $("#btnStart").disabled = on;
  $("#btnSource").disabled = on;
  $("#btnCancel").classList.toggle("hidden", !on);
  $("#btnOpenOut").classList.toggle("hidden", on);
  $$("#tab-assets .btn, #tab-assets input").forEach((b) => (b.disabled = on));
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
  const pr = $(".progress");
  pr.classList.toggle("done", j.status === "done");
  pr.classList.toggle("fail", j.status === "error" || j.status === "cancelled");
  const titles = { running: "완성본 만드는 중", done: "완성", error: "일부 실패", cancelled: "취소됨" };
  $("#jobTitle").textContent = titles[j.status] || "";
  if (j.status === "running") {
    $("#jobLine").textContent = `클립 ${j.clip_index}/${j.clip_count} · ${j.clip_name} · ${Math.round(j.clip_progress * 100)}%  (전체 ${pct}%)`;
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
          <span class="muted small">원본 ${esc(x.start)} ~ ${esc(x.end)}${x.midroll ? " · 중간광고 " + esc(x.midroll) : ""}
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
  return `<div class="asset ${it.enabled ? "" : "off"}">
    ${opts.order ? `<div class="ord"><button class="btn sm icon" data-move="${it.id}:-1" ${opts.first ? "disabled" : ""}>▲</button>
      <button class="btn sm icon" data-move="${it.id}:1" ${opts.last ? "disabled" : ""}>▼</button></div>` : ""}
    <div class="info">
      <div class="nm" title="${esc(it.name)}">${opts.label ? `<b>${esc(opts.label)}</b> · ` : ""}${esc(it.name)}</div>
      <div class="muted small">${esc(it.summary)} · ${fmtTc(it.duration, 1)}</div>
      ${it.issues?.length ? `<div class="issues">참고: ${esc(it.issues.join(", "))} (자르지 않고 그대로 사용)</div>` : ""}
    </div>
    <label class="toggle"><input type="checkbox" data-toggle="${it.id}" ${it.enabled ? "checked" : ""}> 사용</label>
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
  renderCompose();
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
$("#tab-assets").addEventListener("change", (e) => {
  if (e.target.dataset.toggle) libCall("", "asset_toggle", e.target.dataset.toggle, e.target.checked);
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
async function call_quiet(name, ...args) {  // 자동 확인은 인터넷이 안 돼도 조용히 넘어감
  try { return await window.pywebview.api[name](...args); } catch (e) { return null; }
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
  $("#btnStart").disabled = true;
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
      $("#btnStart").disabled = jobRunning();
    }
  }, 500);
});

// ---------- 시작 ----------
async function boot() {
  const r = await call("init");
  if (!r.ok) return;
  S.settings = r.settings; S.library = r.library; S.version = r.version;
  $("#ver").textContent = "v" + r.version; $("#ver2").textContent = r.version;
  $("#dataDir").textContent = r.data_dir;
  showSettings(); renderAssets();
  const d = r.settings.draft;
  if (d && d.clips) S.clips = d.clips;
  if (!S.clips.length) addClip();
  S.sel = 0;
  renderClips();
  if (d && d.source) {
    const s = await call("load_source", d.source);
    if (s.ok) showSource(s);
  }
  const st = await call("job_status");  // 화면을 새로 고쳤을 때 진행 중 작업 이어 보기
  if (st.ok && st.job.status === "running") { $("#jobCard").classList.remove("hidden"); setRunning(true); poll(); }
  $("#chkAutoUpd").checked = r.settings.auto_update_check !== false;
  if (r.settings.auto_update_check !== false) checkUpdate(false);
  const g = await call("detect_gpu");
  const gname = g.ok && g.gpu ? g.gpu : null;
  $("#gpuName").textContent = gname ? `${gname} 사용 가능 ("빠른 처리" 선택 시)` : "사용 가능한 그래픽카드 인코더 없음 (CPU로 처리)";
  $("#gpuNote").textContent = gname ? `— ${gname}` : "— 이 PC에서는 사용할 수 없어 CPU로 처리";
}
if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);
