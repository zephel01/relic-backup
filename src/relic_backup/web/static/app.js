"use strict";
// relic の設定画面。値はすべて textContent / value で入れる（HTML として解釈させない）。

let S = null;          // サーバーの状態
let C = null;          // 編集中の設定
let saved = "";        // 保存済みの設定（変更検知用）
let polling = null;

const $ = (id) => document.getElementById(id);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "checked" || k === "disabled") e[k] = !!v;
    else e.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) e.append(c);
  return e;
};

async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Relic": "1" }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(j.error || r.statusText), { details: j.details });
  return j;
}

function banner(text, ok = false) {
  const b = $("banner");
  b.textContent = text;
  b.className = "banner" + (ok ? " ok" : "");
  if (ok) setTimeout(() => b.classList.add("hidden"), 4000);
}

function markDirty() {
  $("dirty").classList.toggle("hidden", JSON.stringify(C) === saved);
}

async function load(keepEdits = false) {
  S = await api("/api/state");
  if (!keepEdits || !C) {
    C = structuredClone(S.config);
    saved = JSON.stringify(C);
  }
  render();
  if (S.job.running && !polling) startPolling();
}

function sel(name) {
  C.tools = C.tools || {};
  if (!C.tools[name]) {
    const t = S.tools.find((x) => x.name === name);
    C.tools[name] = { ...t.selection, skip: [...(t.selection.skip || [])] };
  }
  C.tools[name].skip = C.tools[name].skip || [];
  return C.tools[name];
}

function renderStatus() {
  const st = $("status");
  st.textContent = "";
  const lr = S.last_run || {};
  if (lr.time) {
    const ok = (lr.results || []).length && lr.results.every((r) => r.ok);
    st.append("前回: " + lr.time + " ", el("b", { class: ok ? "ok" : "ng", text: ok ? "成功" : "失敗あり" }));
  } else st.append("まだ一度も保存していない");
  if (S.job.running) st.append("　実行中: " + S.job.kind);
  for (const id of ["btn-save", "btn-dry", "btn-check"]) $(id).disabled = S.job.running;
}

const LABEL = () => Object.fromEntries(S.items);

// 選んでいる中身だけのサイズを、画面で計算し直す（保存前の変更もすぐ反映する）
function activeItems(t, s) {
  if (!s.enabled) return [];
  const skip = new Set(s.skip || []);
  return Object.keys(t.items).filter((k) => !skip.has(k) && (k === "history" ? s.history : s.config));
}
function humanBytes(n) {
  const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; let f = n;
  while (f >= 1024 && i < u.length - 1) { f /= 1024; i++; }
  return i === 0 ? `${f} B` : `${f.toFixed(1)} ${u[i]}`;
}
function sizeOf(t, keys) { return keys.reduce((a, k) => a + (t.items[k] ? t.items[k].size : 0), 0); }

function renderTools() {
  const tb = $("tools-body");
  tb.textContent = "";
  const all = $("show-all").checked;
  const label = LABEL();
  for (const t of S.tools) {
    if (t.extra) continue;
    if (!t.installed && !all) continue;
    const s = C.tools && C.tools[t.name] ? C.tools[t.name] : t.selection;
    const act = activeItems(t, s).filter((k) => t.items[k].paths.length);   // 見つかった種類だけ
    const itemRows = Object.entries(t.items).map(([k, it]) => {
      const parentOn = s.enabled && (k === "history" ? s.history : s.config);
      return el("li", { class: "item" },
        el("label", { class: "inline" },
          el("input", { type: "checkbox", checked: parentOn && !(s.skip || []).includes(k), disabled: !parentOn,
            onchange: (e) => {
              const x = sel(t.name);
              x.skip = x.skip.filter((v) => v !== k);
              if (!e.target.checked) x.skip.push(k);
              markDirty(); renderTools();
            } }),
          el("span", { text: label[k] || k }),
          el("span", { class: "isize", text: it.human })),
        it.paths.length ? el("ul", { class: "ipaths" }, ...it.paths.map(([p, sz]) => el("li", { text: `${p}（${humanBytes(sz)}）` }))) : null);
    });
    const skipped = t.secrets_skipped.map((p) => el("li", { class: "secret", text: `保存しない（認証情報）: ${p}` }));
    const nameCell = el("td", {},
      el("span", { class: "tname", text: t.title }),
      t.verified ? null : el("span", { class: "badge y", text: "場所は未確認" }),
      t.installed ? null : el("span", { class: "badge", text: "見つからない" }),
      t.note ? el("div", { class: "note", text: t.note }) : null,
      itemRows.length ? el("details", {}, el("summary", { text: `中身を選ぶ（${activeItems(t, s).length}/${itemRows.length}）` }),
        el("ul", { class: "items" }, ...itemRows, ...skipped)) : null,
    );
    const cb = (key) => el("td", {}, el("input", {
      type: "checkbox", checked: s[key], disabled: key !== "enabled" && !s.enabled,
      onchange: (e) => { sel(t.name)[key] = e.target.checked; markDirty(); renderTools(); },
    }));
    const plain = act.filter((k) => k !== "history" && k !== "redact");
    tb.append(el("tr", { class: t.installed ? "" : "absent" }, nameCell, cb("enabled"), cb("config"), cb("history"),
      el("td", { class: "num", text: plain.length ? humanBytes(sizeOf(t, plain)) : "-" }),
      el("td", { class: "num", text: act.includes("history") ? humanBytes(sizeOf(t, ["history"])) : "-" }),
      el("td", { class: "num", text: act.includes("redact") && t.files.redact ? `${t.files.redact} 件 / ${humanBytes(sizeOf(t, ["redact"]))}` : "-" })));
  }
}

function renderExtras() {
  const box = $("extras");
  box.textContent = "";
  (C.extra || []).forEach((x, i) => {
    const st = S.tools.find((t) => t.extra && t.name === x.name);
    const info = st ? (st.installed ? `${humanBytes(sizeOf(st, Object.keys(st.items)))}（${Object.values(st.items).reduce((a, it) => a + it.files, 0)} ファイル）` : "見つからない")
      : "「設定を保存」後にサイズを表示";
    const text = (label, key, attrs = {}) => el("label", { class: attrs.wide ? "wide" : "" }, label,
      el("input", { type: "text", value: attrs.list ? (x[key] || []).join(", ") : (x[key] || ""), placeholder: attrs.ph || "",
        oninput: (e) => {
          x[key] = attrs.list ? e.target.value.split(",").map((v) => v.trim()).filter(Boolean) : e.target.value;
          markDirty();
        } }));
    box.append(el("div", { class: "card" },
      el("div", { class: "dest-head" },
        el("span", { class: "t", text: x.name || "(名前なし)" }),
        el("span", { class: "msg", text: info }),
        el("label", { class: "inline" }, el("input", { type: "checkbox", checked: x.enabled !== false,
          onchange: (e) => { x.enabled = e.target.checked; markDirty(); } }), "使う"),
        el("label", { class: "inline" }, el("input", { type: "checkbox", checked: !!x.redact,
          onchange: (e) => { x.redact = e.target.checked; markDirty(); } }), "キーを伏せて保存（ファイルだけ）"),
        el("button", { class: "danger", text: "削除", onclick: () => { C.extra.splice(i, 1); markDirty(); renderExtras(); } })),
      el("div", { class: "dest" },
        text("名前", "name", { ph: "scripts" }),
        text("パス（ファイル・フォルダ・ワイルドカード）", "path", { ph: "~/scripts", wide: true }),
        text("除外（カンマ区切り。例: node_modules, *.log, .venv）", "exclude", { wide: true, list: true }))));
  });
}

function addExtra() {
  C.extra = C.extra || [];
  let n = "extra"; let i = 1;
  while (C.extra.some((x) => x.name === n)) n = "extra" + (++i);
  C.extra.push({ name: n, path: "", redact: false, exclude: [], enabled: true });
  markDirty();
  renderExtras();
}

const TEMPLATES = {
  local: { type: "local", repository: "/mnt/nas-backup/relic", password: "op://Private/relic-backup/password", marker: "/mnt/nas-backup/.relic-target" },
  s3: { type: "s3", repository: "s3:https://<account>.r2.cloudflarestorage.com/<bucket>/relic", password: "op://Private/relic-backup/password",
    env: { AWS_ACCESS_KEY_ID: "op://Private/R2 relic/access-key-id", AWS_SECRET_ACCESS_KEY: "op://Private/R2 relic/secret-access-key" } },
  b2: { type: "b2", repository: "b2:<bucket>:relic", password: "op://Private/relic-backup/password",
    env: { B2_ACCOUNT_ID: "op://Private/B2 relic/key-id", B2_ACCOUNT_KEY: "op://Private/B2 relic/application-key" } },
  sftp: { type: "sftp", repository: "sftp:user@host:/backup/relic", password: "op://Private/relic-backup/password" },
};

function envToText(env) { return Object.entries(env || {}).map(([k, v]) => `${k}=${v}`).join("\n"); }
function textToEnv(t) {
  const o = {};
  for (const line of t.split("\n")) { const i = line.indexOf("="); if (i > 0) o[line.slice(0, i).trim()] = line.slice(i + 1).trim(); }
  return o;
}

function renderDests() {
  const box = $("dests");
  box.textContent = "";
  (C.destinations || []).forEach((d, i) => {
    const msg = el("span", { class: "msg" });
    const field = (label, key, attrs = {}) => el("label", { class: attrs.wide ? "wide" : "" }, label,
      el("input", { type: "text", value: d[key] || "", placeholder: attrs.ph || "", oninput: (e) => { d[key] = e.target.value; markDirty(); } }));
    const typeSel = el("select", { onchange: (e) => { d.type = e.target.value; markDirty(); } },
      ...["local", "sftp", "s3", "b2", "rest"].map((v) => { const o = el("option", { value: v, text: v }); if (v === d.type) o.selected = true; return o; }));
    box.append(el("div", { class: "card" },
      el("div", { class: "dest-head" },
        el("span", { class: "t", text: d.name || "(名前なし)" }),
        el("label", { class: "inline" }, el("input", { type: "checkbox", checked: d.enabled !== false, onchange: (e) => { d.enabled = e.target.checked; markDirty(); } }), "使う"),
        el("button", { class: "ghost", text: "接続テスト", onclick: async () => {
          msg.textContent = "確認中…"; msg.className = "msg";
          try { const r = await api("/api/test-dest", { dest: d }); msg.textContent = r.message; msg.className = "msg " + (r.ok ? "ok" : "ng"); }
          catch (e) { msg.textContent = e.message; msg.className = "msg ng"; }
        } }),
        el("button", { class: "ghost", text: "初期化", onclick: async () => {
          if (JSON.stringify(C) !== saved) return banner("先に「設定を保存」を押してください");
          await api("/api/init-dest", { name: d.name }); startPolling(); switchTab("log");
        } }),
        el("button", { class: "danger", text: "削除", onclick: () => { C.destinations.splice(i, 1); markDirty(); renderDests(); } }),
      ),
      msg,
      el("div", { class: "dest" },
        field("名前", "name", { ph: "nas" }),
        el("label", {}, "種類", typeSel),
        field("目印ファイル（任意）", "marker", { ph: "/mnt/nas-backup/.relic-target" }),
        field("リポジトリ", "repository", { wide: true }),
        field("パスワード（op://… / file:… / env:…）", "password", { wide: true }),
        el("label", { class: "wide" }, "環境変数（鍵など。1行に KEY=参照）",
          el("textarea", { oninput: (e) => { d.env = textToEnv(e.target.value); markDirty(); } }, envToText(d.env))),
      )));
  });
}

function addDest(kind) {
  C.destinations = C.destinations || [];
  let n = kind === "local" ? "nas" : kind;
  while (C.destinations.some((d) => d.name === n)) n += "2";
  C.destinations.push({ name: n, enabled: true, ...structuredClone(TEMPLATES[kind]) });
  markDirty();
  renderDests();
}

function renderProjects() {
  C.projects = C.projects || { roots: [], max_depth: 4 };
  C.inventory = C.inventory || { enabled: true };
  $("proj-roots").value = (C.projects.roots || []).join("\n");
  $("proj-depth").value = C.projects.max_depth ?? 4;
  $("inv-enabled").checked = C.inventory.enabled !== false;
}

function renderSched() {
  $("sched-enabled").checked = !!C.schedule.enabled;
  $("sched-time").value = C.schedule.time || "03:45";
  $("sched-status").textContent = S.schedule_status;
  $("keep-daily").value = C.retention.daily;
  $("keep-weekly").value = C.retention.weekly;
  $("keep-monthly").value = C.retention.monthly;
  $("check-subset").value = C.check.read_subset;
  $("check-files").value = C.check.restore_test_files;
  $("host-label").value = C.general.host_label || "";
}

function renderLog() {
  const lr = S.last_run || {};
  const box = $("last-run");
  box.textContent = "";
  if (!lr.time) box.append(el("div", { class: "hint", text: "まだ実行していない" }));
  for (const r of lr.results || []) {
    box.append(el("div", { class: "res" },
      el("span", { class: r.ok ? "ok" : "ng", text: r.ok ? "OK" : "NG" }),
      el("span", { text: r.name }),
      el("span", { text: r.ok ? `snapshot ${r.snapshot} / 新規 ${r.files_new ?? "-"} / 変更 ${r.files_changed ?? "-"}` : (r.error || "") })));
  }
  for (const w of lr.secret_warnings || []) {
    box.append(el("div", { class: "res" }, el("span", { class: "ng", text: "注意" }), el("span", { text: `秘密らしい値 ${w.count} 件${w.kinds ? "（" + Object.entries(w.kinds).map(([k, v]) => `${k} ${v}`).join("、") + "）" : ""}: ${w.path}` })));
  }
  $("joblog").textContent = (S.job.lines || []).join("\n") || "（なし）";
}

function render() {
  $("cfgpath").textContent = "設定ファイル: " + S.config_path;
  renderStatus(); renderTools(); renderExtras(); renderProjects(); renderDests(); renderSched(); renderLog(); markDirty();
}

function switchTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + name));
}

function startPolling() {
  if (polling) return;
  polling = setInterval(async () => {
    await load(true);
    if (!S.job.running) {
      clearInterval(polling); polling = null;
      const res = S.job.result;
      if (res && res.error) banner("失敗: " + res.error);
      else banner(S.job.kind + " が終わった", true);
    }
  }, 1500);
}

async function runJob(path, body) {
  try {
    if (JSON.stringify(C) !== saved) return banner("先に「設定を保存」を押してください");
    const r = await api(path, body || {});
    if (!r.ok) return banner(r.error || "開始できなかった");
    switchTab("log"); startPolling(); await load(true);
  } catch (e) { banner(e.message); }
}

function bindNumber(id, obj, key, cast = Number) {
  $(id).addEventListener("input", (e) => { C[obj][key] = cast(e.target.value); markDirty(); });
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("show-all").addEventListener("change", renderTools);
  $("add-extra").addEventListener("click", addExtra);
  $("proj-roots").addEventListener("input", (e) => {
    C.projects.roots = e.target.value.split("\n").map((v) => v.trim()).filter(Boolean); markDirty();
  });
  $("proj-depth").addEventListener("input", (e) => { C.projects.max_depth = parseInt(e.target.value || "4", 10); markDirty(); });
  $("inv-enabled").addEventListener("change", (e) => { C.inventory.enabled = e.target.checked; markDirty(); });
  $("btn-save").addEventListener("click", () => runJob("/api/save"));
  $("btn-dry").addEventListener("click", () => runJob("/api/save", { dry_run: true }));
  $("btn-check").addEventListener("click", () => runJob("/api/check"));
  for (const k of ["local", "s3", "b2", "sftp"]) $("add-" + k).addEventListener("click", () => addDest(k));
  $("sched-enabled").addEventListener("change", (e) => { C.schedule.enabled = e.target.checked; markDirty(); });
  $("sched-time").addEventListener("input", (e) => { C.schedule.time = e.target.value; markDirty(); });
  bindNumber("keep-daily", "retention", "daily", (v) => parseInt(v || "0", 10));
  bindNumber("keep-weekly", "retention", "weekly", (v) => parseInt(v || "0", 10));
  bindNumber("keep-monthly", "retention", "monthly", (v) => parseInt(v || "0", 10));
  bindNumber("check-subset", "check", "read_subset", String);
  bindNumber("check-files", "check", "restore_test_files", (v) => parseInt(v || "0", 10));
  bindNumber("host-label", "general", "host_label", String);
  $("sched-install").addEventListener("click", async () => {
    if (JSON.stringify(C) !== saved) return banner("先に「設定を保存」を押してください");
    const r = await api("/api/schedule", { action: "install" }); banner(r.messages.join(" / "), true); load(true);
  });
  $("sched-uninstall").addEventListener("click", async () => {
    const r = await api("/api/schedule", { action: "uninstall" }); banner(r.messages.join(" / "), true); load(true);
  });
  $("btn-revert").addEventListener("click", () => { C = JSON.parse(saved); render(); });
  $("btn-apply").addEventListener("click", async () => {
    try {
      const r = await api("/api/config", { config: C }); saved = JSON.stringify(C); markDirty();
      banner("設定を保存した" + (r.messages && r.messages.length ? "：" + r.messages.join(" / ") : ""), true); await load(true);
    }
    catch (e) { banner(e.message + (e.details ? "：" + e.details.join(" / ") : "")); }
  });
  window.addEventListener("beforeunload", (e) => { if (JSON.stringify(C) !== saved) e.preventDefault(); });
  try { await load(); } catch (e) { banner("読み込めなかった: " + e.message); }
});
