/* Zakupy — PWA listy zakupów dla Home Assistant. Wersja __VERSION__ */
"use strict";
(() => {
const VERSION = "__VERSION__";
const BASE = "/zakupy/";
const CLIENT_ID = location.origin + BASE;
const REDIRECT_URI = location.origin + BASE + "?auth=1";
const LS = { tokens: "zakupy.tokens", oauth: "zakupy.oauth_state", cache: "zakupy.cache",
             outbox: "zakupy.outbox", filter: "zakupy.filter" };
const NEED_LOGIN = new Error("need_login");

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const lsGet = (k, d = null) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* pełny/zablokowany */ } };
const lsDel = (k) => { try { localStorage.removeItem(k); } catch { /* */ } };
const rid = () => (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36));

// ------------------------------------------------------------------ tekst
function normalize(t) {
  return String(t).toLowerCase().replace(/ł/g, "l").normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, " ").trim();
}
const QTY_RE = /^(\d+(?:[.,]\d+)?\s*(?:[x×*]|szt\.?|g|gr|dag|dkg|kg|ml|l|op\.?|opak\.?)?)\s+(.+)$/i;
const QTY_X_RE = /^(\d+(?:[.,]\d+)?)\s*[x×*]\s*(.+)$/i;
function splitQty(text) {
  const t = text.trim().replace(/\s+/g, " ");
  let m = t.match(QTY_X_RE);
  if (m) return [m[1] + "x", m[2]];
  m = t.match(QTY_RE);
  if (m) return [m[1].replace(/\s+/g, ""), m[2]];
  return ["", t];
}
function lev1(a, b) { // czy odległość edycyjna <= 1
  if (a === b) return true;
  const la = a.length, lb = b.length;
  if (Math.abs(la - lb) > 1) return false;
  if (la === lb) { // zamiana sąsiednich liter („pomidro” → „pomidor”)
    const d = []; for (let k = 0; k < la; k++) if (a[k] !== b[k]) d.push(k);
    if (d.length === 2 && d[1] === d[0] + 1 && a[d[0]] === b[d[1]] && a[d[1]] === b[d[0]]) return true;
  }
  let i = 0, j = 0, diff = 0;
  while (i < la && j < lb) {
    if (a[i] === b[j]) { i++; j++; continue; }
    if (++diff > 1) return false;
    if (la > lb) i++; else if (lb > la) j++; else { i++; j++; }
  }
  return diff + (la - i) + (lb - j) <= 1;
}

// ------------------------------------------------------------------ auth
async function tokenRequest(params) {
  const r = await fetch("/auth/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ ...params, client_id: CLIENT_ID }),
  });
  if (!r.ok) { const e = new Error("token " + r.status); e.status = r.status; throw e; }
  return r.json();
}
function saveTokens(t) {
  const old = lsGet(LS.tokens) || {};
  lsSet(LS.tokens, { access_token: t.access_token, refresh_token: t.refresh_token || old.refresh_token,
    expires: Date.now() + (t.expires_in || 1800) * 1000 });
}
function startLogin() {
  const state = rid();
  lsSet(LS.oauth, state);
  const q = new URLSearchParams({ response_type: "code", client_id: CLIENT_ID, redirect_uri: REDIRECT_URI, state });
  location.href = "/auth/authorize?" + q.toString();
}
async function handleCallback() {
  const p = new URLSearchParams(location.search);
  if (!p.has("auth")) return;
  history.replaceState(null, "", BASE);
  const code = p.get("code");
  if (!code || p.get("state") !== lsGet(LS.oauth)) throw new Error("Nieprawidłowa odpowiedź logowania");
  lsDel(LS.oauth);
  saveTokens(await tokenRequest({ grant_type: "authorization_code", code }));
}
async function accessToken() {
  const t = lsGet(LS.tokens);
  if (!t || !t.refresh_token) throw NEED_LOGIN;
  if (Date.now() < t.expires - 60000) return t.access_token;
  try {
    saveTokens(await tokenRequest({ grant_type: "refresh_token", refresh_token: t.refresh_token }));
  } catch (e) {
    if (e.status === 400 || e.status === 401 || e.status === 403) { lsDel(LS.tokens); throw NEED_LOGIN; }
    throw e;
  }
  return lsGet(LS.tokens).access_token;
}
async function logout() {
  const t = lsGet(LS.tokens);
  lsDel(LS.tokens); lsDel(LS.cache); lsDel(LS.outbox);
  if (t?.refresh_token) {
    try { await fetch("/auth/token", { method: "POST", body: new URLSearchParams({ action: "revoke", token: t.refresh_token }) }); } catch { /* */ }
  }
  location.reload();
}

// ------------------------------------------------------------- połączenie
class Conn {
  constructor() { this.ws = null; this.ready = false; this.pending = new Map(); this.id = 1; this.backoff = 1000; this.timer = null; }
  async connect() {
    clearTimeout(this.timer);
    if (this.ws && this.ws.readyState <= 1) return;
    setStatus("connecting");
    let token;
    try { token = await accessToken(); }
    catch (e) { if (e === NEED_LOGIN) { showLogin(); return; } return this.retry(); }
    const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/api/websocket");
    this.ws = ws; this.id = 1;
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.type === "auth_required") ws.send(JSON.stringify({ type: "auth", access_token: token }));
      else if (m.type === "auth_ok") { this.ready = true; this.backoff = 1000; onConnected(); }
      else if (m.type === "auth_invalid") { const t = lsGet(LS.tokens); if (t) { t.expires = 0; lsSet(LS.tokens, t); } ws.close(); }
      else if (m.type === "result") {
        const p = this.pending.get(m.id);
        if (p) { this.pending.delete(m.id); m.success ? p.res(m.result) : p.rej(m.error || {}); }
      } else if (m.type === "event" && m.id === this.subId) onSnapshot(m.event);
      else if (m.type === "pong") this.lastPong = Date.now();
    };
    ws.onclose = () => {
      if (this.ws !== ws) return;
      this.ready = false; this.ws = null;
      for (const p of this.pending.values()) p.rej({ code: "offline" });
      this.pending.clear();
      setStatus("offline");
      this.retry();
    };
  }
  retry() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.connect(), this.backoff);
    this.backoff = Math.min(this.backoff * 2, 30000);
  }
  send(msg) {
    return new Promise((res, rej) => {
      if (!this.ready) return rej({ code: "offline" });
      const id = this.id++;
      this.pending.set(id, { res, rej });
      this.ws.send(JSON.stringify({ ...msg, id }));
    });
  }
  subscribe(catalogRev) {
    const id = this.id++;
    this.subId = id;
    this.pending.set(id, { res: () => {}, rej: () => {} });
    this.ws.send(JSON.stringify({ id, type: "zakupy/subscribe", catalog_rev: catalogRev }));
  }
  check() { // po powrocie aplikacji z tła — czy połączenie żyje?
    if (!this.ready) { this.backoff = 1000; return this.connect(); }
    const sent = Date.now();
    try { this.ws.send(JSON.stringify({ id: this.id++, type: "ping" })); } catch { /* */ }
    setTimeout(() => { if (this.ws && (this.lastPong || 0) < sent) this.ws.close(); }, 4000);
  }
}
const conn = new Conn();

// ------------------------------------------------------------------ stan
const cached = lsGet(LS.cache) || {};
const S = {
  items: cached.items || [], shops: cached.shops || [], categories: cached.categories || [],
  catalog: cached.catalog || [], catalogRev: cached.catalog_rev ?? -1,
  filter: lsGet(LS.filter, ""), outbox: lsGet(LS.outbox, []), synced: false,
};
let catIndex = [];
function indexCatalog() {
  catIndex = S.catalog.map((c) => ({ ...c, n: normalize(c.name), words: normalize(c.name).split(" ") }));
}
indexCatalog();

function onSnapshot(ev) {
  S.items = ev.items; S.shops = ev.shops; S.categories = ev.categories;
  if (ev.catalog) { S.catalog = ev.catalog; S.catalogRev = ev.catalog_rev; indexCatalog(); }
  S.synced = true;
  if (S.filter && !S.shops.some((s) => s.name === S.filter)) setFilter("");
  lsSet(LS.cache, { items: S.items, shops: S.shops, categories: S.categories, catalog: S.catalog, catalog_rev: S.catalogRev });
  render();
}
function onConnected() {
  setStatus("online");
  conn.subscribe(S.catalogRev);
  flushOutbox();
}

// --------------------------------------------- kolejka (działa offline)
function enqueue(msg) {
  msg._q = rid();
  S.outbox.push(msg);
  lsSet(LS.outbox, S.outbox);
  render();
  flushOutbox();
  return msg._q;
}
let flushing = false;
async function flushOutbox() {
  if (flushing || !conn.ready) return;
  flushing = true;
  try {
    while (S.outbox.length && conn.ready) {
      const msg = S.outbox[0];
      const { _q, ...payload } = msg;
      try {
        const res = await conn.send(payload);
        if (payload.type === "zakupy/item/add" && res && res.created === false) {
          toast(`„${res.item.qty ? res.item.qty + " " : ""}${res.item.name}” już jest na liście`);
        }
      } catch (err) {
        if (err.code === "offline") break;
        toast(err.message || "Błąd zapisu");
      }
      S.outbox.shift();
      lsSet(LS.outbox, S.outbox);
    }
  } finally { flushing = false; render(); }
}
function viewItems() { // stan serwera + operacje oczekujące w kolejce
  let items = S.items.map((i) => ({ ...i }));
  for (const m of S.outbox) {
    if (m.type === "zakupy/item/update") {
      const it = items.find((i) => i.id === m.item_id);
      if (it) {
        if ("done" in m) it.done = m.done;
        if ("category" in m) it.category = m.category;
        if ("shop" in m) it.shop = m.shop;
        if ("text" in m) { const [q, n] = splitQty(m.text); it.qty = q || null; it.name = n; }
      }
    } else if (m.type === "zakupy/item/delete") items = items.filter((i) => !m.item_ids.includes(i.id));
    else if (m.type === "zakupy/clear_done") items = items.filter((i) => !i.done);
    else if (m.type === "zakupy/item/add") {
      const [q, n] = splitQty(m.text);
      const known = findCatalog(n);
      items.push({ id: "q-" + m._q, name: known ? known.name : n, qty: q || null,
        category: known ? known.category : "inne", shop: m.shop || null, done: false, pending: true });
    }
  }
  return items;
}
function findCatalog(name) {
  const key = normalize(name).split(" ").sort().join(" ");
  return catIndex.find((c) => c.key === key);
}

// ------------------------------------------------------------- akcje
function addText(text) {
  text = text.trim();
  if (!text) return;
  const [, name] = splitQty(text);
  if (!normalize(name)) return;
  enqueue({ type: "zakupy/item/add", text, shop: S.filter || null });
}
function toggle(id) {
  const it = viewItems().find((i) => i.id === id);
  if (!it || it.pending) return;
  enqueue({ type: "zakupy/item/update", item_id: id, done: !it.done });
}
function deleteItem(id) {
  const it = viewItems().find((i) => i.id === id);
  if (!it || it.pending) return;
  enqueue({ type: "zakupy/item/delete", item_ids: [id] });
  toast(`Usunięto: ${it.name}`, "Cofnij", () =>
    enqueue({ type: "zakupy/item/add", text: (it.qty ? it.qty + " " : "") + it.name, shop: it.shop || null }));
}
function setFilter(f) { S.filter = f; lsSet(LS.filter, f); render(); }

// ------------------------------------------------------------- render
function setStatus(s) { const el = $("#status"); el.className = "status " + s; el.title = { online: "Połączono", offline: "Brak połączenia — zmiany zapiszą się później", connecting: "Łączenie…" }[s] || ""; }
function catMap() { const m = {}; S.categories.forEach((c, i) => (m[c.id] = { ...c, order: i })); return m; }
function itemHtml(i) {
  const cls = ["item", i.done && "done", i.pending && "pending"].filter(Boolean).join(" ");
  const shop = !S.filter && i.shop ? `<span class="shop">${esc(i.shop)}</span>` : "";
  return `<div class="${cls}" data-id="${esc(i.id)}">${i.pending ? "" : `<div class="swipe-bg">Usuń 🗑</div>`}<div class="row">
    <button class="tap" data-act="toggle"><span class="check">${i.done ? "✓" : ""}</span>
    <span class="txt">${i.qty ? `<span class="qty">${esc(i.qty)}</span>` : ""}${esc(i.name)}</span>${shop}</button>
    ${i.pending ? "" : `<button class="more" data-act="edit" aria-label="Edytuj">⋯</button>`}</div></div>`;
}
function render() {
  const items = viewItems();
  const visible = items.filter((i) => !S.filter || !i.shop || i.shop === S.filter);
  const todo = visible.filter((i) => !i.done);
  const done = visible.filter((i) => i.done).sort((a, b) => (b.done_at || 0) - (a.done_at || 0));
  $("#count").textContent = todo.length || "";

  // sklepy
  const allTodo = items.filter((i) => !i.done);
  const shopsHtml = [`<button class="chip ${S.filter ? "" : "on"}" data-shop="">Wszystko<small>${allTodo.length}</small></button>`]
    .concat(S.shops.map((s) => {
      const n = allTodo.filter((i) => !i.shop || i.shop === s.name).length;
      return `<button class="chip ${S.filter === s.name ? "on" : ""}" data-shop="${esc(s.name)}">${esc(s.name)}<small>${n}</small></button>`;
    }));
  $("#shops").innerHTML = S.shops.length ? shopsHtml.join("") : "";
  $("#shops").hidden = !S.shops.length;
  $("#add").placeholder = S.filter ? `Dodaj do: ${S.filter}` : "Dodaj produkt, np. 6x mleko";

  // lista
  const cm = catMap();
  const groups = new Map();
  for (const i of todo) { const k = cm[i.category] ? i.category : "inne"; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(i); }
  const ordered = [...groups.entries()].sort((a, b) => (cm[a[0]]?.order ?? 999) - (cm[b[0]]?.order ?? 999));
  let html = "";
  if (!todo.length) {
    html += `<div class="empty"><div class="big">${done.length ? "🎉" : "🧺"}</div>${done.length ? "Wszystko kupione!" : "Lista jest pusta.<br>Dopisz coś powyżej."}</div>`;
  }
  for (const [cid, list] of ordered) {
    const c = cm[cid] || { icon: "🛒", name: "Inne" };
    html += `<section class="group"><h3>${esc(c.icon)} ${esc(c.name)}</h3><div class="items">${list.map(itemHtml).join("")}</div></section>`;
  }
  if (done.length) {
    html += `<div class="done-head"><h3>W koszyku (${done.length})</h3><button data-act="clear">Wyczyść</button></div>
      <div class="items">${done.map(itemHtml).join("")}</div>`;
  }
  $("#list").innerHTML = html;
  renderQuick(items);
}
function renderQuick(items) {
  const onList = new Set(items.filter((i) => !i.done).map((i) => normalize(i.name).split(" ").sort().join(" ")));
  const top = catIndex.filter((c) => !onList.has(c.key) && c.count > 1)
    .sort((a, b) => b.count - a.count || b.last - a.last).slice(0, 12);
  const show = top.length && !$("#add").value;
  $("#quick").hidden = !show;
  $("#quick").innerHTML = show ? top.map((c) => `<button class="chip" data-quick="${esc(c.name)}">＋ ${esc(c.name)}</button>`).join("") : "";
}

// ---------------------------------------------------------- podpowiedzi
let suggSel = -1, suggList = [];
function suggest() {
  const raw = $("#add").value;
  const [qty, name] = splitQty(raw);
  const q = normalize(name);
  renderQuick(viewItems());
  if (!q) { hideSugg(); return; }
  const qw = q.split(" ");
  const now = Date.now() / 1000;
  const onList = new Set(viewItems().filter((i) => !i.done).map((i) => normalize(i.name).split(" ").sort().join(" ")));
  const scored = [];
  for (const c of catIndex) {
    let exact = true, ok = true;
    for (const w of qw) {
      if (c.words.some((cw) => cw.startsWith(w))) continue;
      if (w.length >= 4 && c.words.some((cw) => lev1(w, cw.slice(0, w.length)) || lev1(w, cw))) { exact = false; continue; }
      ok = false; break;
    }
    if (!ok) continue;
    let score = (exact ? 100 : 40) + Math.log(1 + (c.count || 0)) * 12;
    if (c.n.startsWith(q)) score += 25;
    const days = (now - (c.last || 0)) / 86400;
    if (days < 30) score += 10 * (1 - days / 30);
    scored.push({ c, score, onList: onList.has(c.key) });
  }
  scored.sort((a, b) => b.score - a.score);
  suggList = scored.slice(0, 7).map((s) => ({ ...s, qty }));
  suggSel = -1;
  const cm = catMap();
  if (!suggList.length) { hideSugg(); return; }
  $("#sugg").innerHTML = suggList.map((s, i) => `<li data-i="${i}" class="${s.onList ? "on-list" : ""}">
    <span>${esc(cm[s.c.category]?.icon || "🛒")}</span>
    <span class="name">${s.qty ? `<b>${esc(s.qty)}</b> ` : ""}${esc(s.c.name)}</span>
    <span class="tag">${s.onList ? "na liście" : esc(cm[s.c.category]?.name || "")}</span></li>`).join("");
  $("#sugg").hidden = false;
}
function hideSugg() { $("#sugg").hidden = true; suggList = []; suggSel = -1; }
function pickSugg(i) {
  const s = suggList[i];
  if (!s) return;
  addText((s.qty ? s.qty + " " : "") + s.c.name);
  $("#add").value = "";
  hideSugg();
  renderQuick(viewItems());
  $("#add").focus();
}

// --------------------------------------------------------------- edycja
let editingId = null;
function openEdit(id) {
  const it = viewItems().find((i) => i.id === id);
  if (!it) return;
  editingId = id;
  $("#editText").value = (it.qty ? it.qty + " " : "") + it.name;
  $("#editCat").innerHTML = S.categories.map((c) => `<option value="${esc(c.id)}" ${c.id === it.category ? "selected" : ""}>${esc(c.icon)} ${esc(c.name)}</option>`).join("");
  $("#editShop").innerHTML = `<option value="">— dowolny sklep —</option>` +
    S.shops.map((s) => `<option ${s.name === it.shop ? "selected" : ""}>${esc(s.name)}</option>`).join("");
  $("#editShop").parentElement.hidden = !S.shops.length;
  const when = it.added_at ? new Date(it.added_at * 1000).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" }) : "";
  $("#editMeta").textContent = [it.added_by && `Dodał(a): ${it.added_by}`, when].filter(Boolean).join(" · ");
  $("#editDlg").showModal();
}
function saveEdit() {
  const it = viewItems().find((i) => i.id === editingId);
  if (!it) return;
  const msg = { type: "zakupy/item/update", item_id: editingId };
  const text = $("#editText").value.trim();
  if (text && text !== (it.qty ? it.qty + " " : "") + it.name) msg.text = text;
  if ($("#editCat").value !== it.category) msg.category = $("#editCat").value;
  const shop = $("#editShop").value || null;
  if (S.shops.length && shop !== (it.shop || null)) msg.shop = shop;
  if (Object.keys(msg).length > 2) enqueue(msg);
}

// ---------------------------------------------------------- ustawienia
let tab = "shops", draftShops = [], draftCats = [], zones = [];
async function openSettings() {
  draftShops = S.shops.map((s) => ({ ...s }));
  draftCats = S.categories.map((c) => ({ ...c }));
  $("#settingsDlg").showModal();
  renderTab();
  try { zones = (await conn.send({ type: "zakupy/zones" })).zones; if (tab === "shops") renderTab(); } catch { /* offline */ }
}
function renderTab() {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  const body = $("#tabBody");
  if (tab === "shops") {
    body.innerHTML = `<p class="hint">Sklep przypisany do strefy HA dostanie powiadomienie, gdy ktoś wejdzie do tej strefy (patrz README). Produkty bez sklepu pokazują się w każdym sklepie.</p>
      ${draftShops.map((s, i) => `<div class="edit-row">
        <input class="field" data-shop-name="${i}" value="${esc(s.name)}" placeholder="Nazwa sklepu">
        <select class="field" data-shop-zone="${i}"><option value="">bez strefy</option>
          ${zones.map((z) => `<option value="${esc(z.entity_id)}" ${z.entity_id === s.zone ? "selected" : ""}>${esc(z.name)}</option>`).join("")}
          ${s.zone && !zones.some((z) => z.entity_id === s.zone) ? `<option value="${esc(s.zone)}" selected>${esc(s.zone)}</option>` : ""}
        </select>
        <button class="mini" data-shop-del="${i}" aria-label="Usuń">🗑</button></div>`).join("")}
      <div class="actions"><button class="secondary" data-act="shop-add">＋ Sklep</button><span class="grow"></span>
      <button class="primary" data-act="shops-save">Zapisz</button></div>`;
  } else if (tab === "cats") {
    body.innerHTML = `<p class="hint">Kolejność kategorii = kolejność na liście. Ustaw ją pod alejki w sklepie.</p>
      ${draftCats.map((c, i) => `<div class="edit-row">
        <input class="field icon-in" data-cat-icon="${i}" value="${esc(c.icon)}">
        <input class="field" data-cat-name="${i}" value="${esc(c.name)}">
        <button class="mini" data-cat-up="${i}" aria-label="W górę">↑</button>
        <button class="mini" data-cat-down="${i}" aria-label="W dół">↓</button>
        ${c.id === "inne" ? `<span class="mini"></span>` : `<button class="mini" data-cat-del="${i}" aria-label="Usuń">🗑</button>`}</div>`).join("")}
      <div class="actions"><button class="secondary" data-act="cat-add">＋ Kategoria</button><span class="grow"></span>
      <button class="primary" data-act="cats-save">Zapisz</button></div>`;
  } else if (tab === "catalog") {
    const q = body.querySelector("#catSearch")?.value || "";
    body.innerHTML = `<input id="catSearch" class="field" placeholder="Szukaj w bazie (${S.catalog.length})" value="${esc(q)}">
      <p class="hint">Baza uczy się sama. Zmiana kategorii tutaj obowiązuje przy kolejnych dodaniach.</p><div id="catList"></div>`;
    renderCatalogList();
    const inp = body.querySelector("#catSearch");
    inp.oninput = renderCatalogList;
    if (q) { inp.focus(); inp.setSelectionRange(q.length, q.length); }
  } else {
    body.innerHTML = `<p class="hint">Dane zapisują się w Home Assistant (encja <b>todo.zakupy</b>). Wersja ${esc(VERSION)}.</p>
      <div class="actions"><button class="secondary" data-act="logout">Wyloguj</button></div>`;
  }
}
function renderCatalogList() {
  const q = normalize($("#catSearch")?.value || "");
  const list = catIndex.filter((c) => !q || c.n.includes(q)).sort((a, b) => b.count - a.count).slice(0, 200);
  const opts = (sel) => S.categories.map((c) => `<option value="${esc(c.id)}" ${c.id === sel ? "selected" : ""}>${esc(c.icon)} ${esc(c.name)}</option>`).join("");
  $("#catList").innerHTML = list.map((c) => `<div class="cat-row">
    <span class="name">${esc(c.name)} <span class="cnt">×${c.count}</span></span>
    <select data-catalog-cat="${esc(c.key)}">${opts(c.category)}</select>
    <button class="mini" data-catalog-del="${esc(c.key)}" aria-label="Usuń z bazy">🗑</button></div>`).join("") || `<p class="hint">Brak wyników.</p>`;
}
function readDrafts() {
  document.querySelectorAll("[data-shop-name]").forEach((el) => (draftShops[+el.dataset.shopName].name = el.value));
  document.querySelectorAll("[data-shop-zone]").forEach((el) => (draftShops[+el.dataset.shopZone].zone = el.value || null));
  document.querySelectorAll("[data-cat-name]").forEach((el) => (draftCats[+el.dataset.catName].name = el.value));
  document.querySelectorAll("[data-cat-icon]").forEach((el) => (draftCats[+el.dataset.catIcon].icon = el.value));
}
async function sendNow(msg, okText) {
  try { await conn.send(msg); if (okText) toast(okText); return true; }
  catch (e) { toast(e.code === "offline" ? "Brak połączenia z Home Assistant" : (e.message || "Błąd")); return false; }
}

// --------------------------------------------------------------- toast
let toastTimer;
function toast(text, action, onAction) {
  const el = $("#toast");
  el.innerHTML = `<span>${esc(text)}</span>${action ? `<button>${esc(action)}</button>` : ""}`;
  if (action) el.querySelector("button").onclick = () => { el.hidden = true; onAction(); };
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), action ? 5000 : 2600);
}

// ------------------------------------------------------------- zdarzenia
function bind() {
  $("#addForm").addEventListener("submit", (e) => {
    e.preventDefault();
    if (suggSel >= 0) return pickSugg(suggSel);
    addText($("#add").value);
    $("#add").value = "";
    hideSugg();
    renderQuick(viewItems());
  });
  $("#add").addEventListener("input", suggest);
  $("#add").addEventListener("keydown", (e) => {
    if ($("#sugg").hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      suggSel = Math.max(-1, Math.min(suggList.length - 1, suggSel + (e.key === "ArrowDown" ? 1 : -1)));
      document.querySelectorAll("#sugg li").forEach((li, i) => li.classList.toggle("sel", i === suggSel));
    } else if (e.key === "Escape") hideSugg();
  });
  $("#add").addEventListener("blur", () => setTimeout(hideSugg, 150));
  $("#sugg").addEventListener("pointerdown", (e) => {
    const li = e.target.closest("li");
    if (li) { e.preventDefault(); pickSugg(+li.dataset.i); }
  });
  $("#quick").addEventListener("click", (e) => {
    const b = e.target.closest("[data-quick]");
    if (b) { addText(b.dataset.quick); toast(`Dodano: ${b.dataset.quick}`); }
  });
  $("#shops").addEventListener("click", (e) => {
    const b = e.target.closest("[data-shop]");
    if (b) setFilter(b.dataset.shop);
  });
  $("#list").addEventListener("click", (e) => {
    if (Date.now() - lastSwipe < 400) { e.preventDefault(); e.stopPropagation(); return; }
    const b = e.target.closest("[data-act]");
    if (!b) return;
    const id = b.closest("[data-id]")?.dataset.id;
    if (b.dataset.act === "toggle") toggle(id);
    else if (b.dataset.act === "edit") openEdit(id);
    else if (b.dataset.act === "clear") {
      const n = viewItems().filter((i) => i.done).length;
      enqueue({ type: "zakupy/clear_done" });
      toast(`Usunięto z koszyka: ${n}`);
    }
  });
  $("#editDlg").addEventListener("close", () => { if ($("#editDlg").returnValue === "save") saveEdit(); });
  $("#editDelete").addEventListener("click", () => {
    const it = viewItems().find((i) => i.id === editingId);
    $("#editDlg").close("delete");
    if (it) deleteItem(it.id);
  });

  $("#btnSettings").addEventListener("click", openSettings);
  $("#settingsClose").addEventListener("click", () => $("#settingsDlg").close());
  document.querySelector(".tabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (b) { readDrafts(); tab = b.dataset.tab; renderTab(); }
  });
  $("#tabBody").addEventListener("click", async (e) => {
    const t = e.target.closest("button");
    if (!t) return;
    readDrafts();
    const d = t.dataset;
    if (d.act === "shop-add") { draftShops.push({ name: "", zone: null }); renderTab(); $("#tabBody").querySelector(`[data-shop-name="${draftShops.length - 1}"]`).focus(); }
    else if (d.shopDel !== undefined) { draftShops.splice(+d.shopDel, 1); renderTab(); }
    else if (d.act === "shops-save") {
      await sendNow({ type: "zakupy/shops/set", shops: draftShops.filter((s) => s.name.trim()).map((s) => ({ name: s.name.trim(), zone: s.zone || null })) }, "Zapisano sklepy");
    } else if (d.act === "cat-add") { draftCats.push({ id: "k" + Date.now().toString(36), name: "Nowa kategoria", icon: "🏷️" }); renderTab(); }
    else if (d.catUp !== undefined) { const i = +d.catUp; if (i > 0) [draftCats[i - 1], draftCats[i]] = [draftCats[i], draftCats[i - 1]]; renderTab(); }
    else if (d.catDown !== undefined) { const i = +d.catDown; if (i < draftCats.length - 1) [draftCats[i + 1], draftCats[i]] = [draftCats[i], draftCats[i + 1]]; renderTab(); }
    else if (d.catDel !== undefined) { draftCats.splice(+d.catDel, 1); renderTab(); }
    else if (d.act === "cats-save") await sendNow({ type: "zakupy/categories/set", categories: draftCats }, "Zapisano kategorie");
    else if (d.catalogDel !== undefined) {
      if (await sendNow({ type: "zakupy/catalog/delete", key: d.catalogDel })) { S.catalog = S.catalog.filter((c) => c.key !== d.catalogDel); indexCatalog(); renderCatalogList(); }
    } else if (d.act === "logout") logout();
  });
  $("#tabBody").addEventListener("change", (e) => {
    const k = e.target.dataset.catalogCat;
    if (k !== undefined) sendNow({ type: "zakupy/catalog/update", key: k, category: e.target.value }, "Zapamiętano kategorię");
  });

  $("#btnLogin").addEventListener("click", startLogin);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && lsGet(LS.tokens)) conn.check(); });
  window.addEventListener("online", () => conn.check());
}

// --------------------------------------------- przesunięcie w lewo = usuń
let lastSwipe = 0;
function bindSwipe() {
  const list = $("#list");
  let sw = null; // { row, item, x, y, dx, horiz, id }
  list.addEventListener("pointerdown", (e) => {
    const row = e.target.closest(".row");
    const item = row && row.parentElement;
    if (!row || !item.dataset.id || item.classList.contains("pending") || (e.pointerType === "mouse" && e.button !== 0)) return;
    sw = { row, item, x: e.clientX, y: e.clientY, dx: 0, horiz: null, id: item.dataset.id, pid: e.pointerId };
  });
  list.addEventListener("pointermove", (e) => {
    if (!sw || e.pointerId !== sw.pid) return;
    const dx = e.clientX - sw.x, dy = e.clientY - sw.y;
    if (sw.horiz === null) {
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
      sw.horiz = Math.abs(dx) > Math.abs(dy) && dx < 0;
      if (!sw.horiz) { sw = null; return; }
      try { sw.row.setPointerCapture(e.pointerId); } catch { /* */ }
      sw.item.classList.add("swiping");
    }
    sw.dx = Math.min(0, dx);
    sw.row.style.transform = `translateX(${sw.dx}px)`;
    sw.item.classList.toggle("armed", -sw.dx > sw.item.offsetWidth * 0.35);
  });
  const end = (e) => {
    if (!sw || e.pointerId !== sw.pid) return;
    const s = sw; sw = null;
    if (!s.horiz) return;
    lastSwipe = Date.now();
    s.item.classList.remove("swiping");
    if (-s.dx > s.item.offsetWidth * 0.35 && e.type === "pointerup") {
      s.row.style.transform = `translateX(-110%)`;
      s.item.classList.add("removing");
      setTimeout(() => deleteItem(s.id), 180);
    } else {
      s.row.style.transform = "";
      s.item.classList.remove("armed");
    }
  };
  list.addEventListener("pointerup", end);
  list.addEventListener("pointercancel", end);
}

function showLogin() { $("#app").hidden = true; $("#login").hidden = false; }
function showApp() { $("#login").hidden = true; $("#app").hidden = false; }

function installHint() {
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (standalone || lsGet("zakupy.hint_closed")) return;
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const b = $("#banner");
  if (ios) {
    b.innerHTML = `<span>📲 Dodaj do ekranu początkowego: <b>Udostępnij</b> → <b>Do ekranu początkowego</b></span><button>OK</button>`;
    b.hidden = false;
  }
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    b.innerHTML = `<span>📲 Zainstaluj Zakupy jako aplikację</span><button>Zainstaluj</button>`;
    b.hidden = false;
    b.querySelector("button").onclick = () => { e.prompt(); b.hidden = true; };
  });
  b.addEventListener("click", (ev) => { if (ev.target.tagName === "BUTTON" && ios) { b.hidden = true; lsSet("zakupy.hint_closed", true); } });
}

// ------------------------------------------------------------------ start
async function main() {
  bind();
  bindSwipe();
  if ("serviceWorker" in navigator && location.protocol === "https:") {
    navigator.serviceWorker.register(BASE + "sw.js", { scope: BASE }).catch(() => {});
  }
  try { await handleCallback(); }
  catch (e) { $("#loginErr").textContent = "Logowanie nie powiodło się: " + e.message; $("#loginErr").hidden = false; showLogin(); return; }
  if (!lsGet(LS.tokens)) { showLogin(); return; }
  showApp();
  render();
  installHint();
  conn.connect();
}
main();
})();
