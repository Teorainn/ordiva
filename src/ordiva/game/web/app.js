/* Ordiva v0.2.0-alpha.2 interface — no build step, no external network dependencies. */
'use strict';
const $ = (s, r = document) => r.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const json = v => esc(JSON.stringify(v, null, 2));
const fmt = v => typeof v === 'object' ? JSON.stringify(v) : String(v ?? '—');
const short = (s, n = 18) => { s = String(s ?? ''); return s.length > n ? s.slice(0, n) + '…' : s; };
const modeName = m => ({tutorial:'教程演练', formal:'正式对局', blank:'空白练习'}[m] || m);
const kindName = k => ({collector:'采集员',raider:'袭击者',guardian:'守卫',wall:'墙',tower:'塔',vault:'信用库'}[k] || k);
const scopeName = s => ({T2:'T2 · 单位卡',T3:'T3 · 房间卡',T4:'T4 · 本体卡'}[s] || s);
const pName = id => { const p = (S.view?.players || []).find(x => x.id === id); return p ? p.name : (id || '公开'); };

const F = Object.create(null);
const S = {
  session:null, view:null, admin:false, tab:'world', selected:null, layer:'__overview',
  debug:{enabled:false, observer:'', full_vision:false, full_intel:false, hide_tick:false},
  model:null, modelLoaded:false, diag:null, archives:[], lastResult:null,
  strategyTab:'llm', plan:null, generated:null, busy:false, ended:false, polling:false, modelAt:0, diagAt:0,
  tutorialOpen:true
};

function value(path, def = '') { return F[path] !== undefined ? F[path] : def; }
function checked(path, def = false) { return F[path] !== undefined ? !!F[path] : def; }
function setPath(path, val) { F[path] = val; }
function toast(message, bad = false) {
  const box = $('#toast'); const el = document.createElement('div');
  el.className = 'msg' + (bad ? ' err' : ''); el.textContent = message; box.appendChild(el);
  setTimeout(() => el.remove(), bad ? 6500 : 3800);
}
function openModal(html) { const m = $('#modal'); m.innerHTML = `<div class="modal-card">${html}</div>`; m.hidden = false; }
function closeModal() { const m = $('#modal'); m.hidden = true; m.innerHTML = ''; }
window.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('#modal').hidden) closeModal(); });

function newRequestId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  return Date.now().toString(36) + '-' + Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
}
function pendingRequestKey(path, body) {
  if (!S.session || !['/api/action', '/api/tick'].includes(path)) return '';
  let h = 2166136261;
  const text = JSON.stringify(body ?? {});
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return 'ordiva.pending:' + S.session.world_id + ':' + S.session.player + ':' + path + ':' + (h >>> 0);
}
async function api(path, opts = {}) {
  const headers = {};
  if (S.session?.token) headers['x-ordiva-token'] = S.session.token;
  if ((opts.method || 'GET').toUpperCase() !== 'GET' && S.session) {
    // A write is bound to the world incarnation and revision the page has
    // actually read.  The server checks these again under its commit lock.
    headers['x-ordiva-world'] = S.session.world_id || '';
    headers['x-ordiva-epoch'] = String(S.session.epoch ?? '');
  }
  let init = {method:opts.method || 'GET', headers};
  if (opts.body !== undefined) { headers['content-type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  const isWrite = init.method.toUpperCase() !== 'GET';
  const pendingKey = isWrite ? pendingRequestKey(path, opts.body) : '';
  let rid = '';
  if (pendingKey) {
    try { rid = sessionStorage.getItem(pendingKey) || ''; } catch (_) {}
    if (!rid) { rid = newRequestId(); try { sessionStorage.setItem(pendingKey, rid); } catch (_) {} }
    headers['x-request-id'] = rid;
  }
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const res = await fetch(path, init);
      const data = await res.json().catch(() => ({ok:false, code:'bad-response', error:'服务端未返回 JSON（HTTP ' + res.status + '）'}));
      // A parsed response is a final answer for this user action. Keep the
      // pending id only when the server may have committed but we could not
      // observe its receipt (transport error or a server-side failure).
      if (pendingKey && res.status < 500 && data.code !== 'bad-response') {
        try { sessionStorage.removeItem(pendingKey); } catch (_) {}
      }
      return {status:res.status, data};
    } catch (e) {
      if (pendingKey && attempt === 0) continue; // same rid, same request; never mint a fresh one
      return {status:0, data:{ok:false, code:'network', error:'无法连接本机 Ordiva 服务：' + e.message}};
    }
  }
  return {status:0, data:{ok:false, code:'network', error:'无法连接本机 Ordiva 服务'}};
}

async function init() {
  const params = new URLSearchParams(location.search);
  const token = params.get('join') || params.get('token') || '';
  if (token) history.replaceState(null, '', location.pathname);
  const r = await api('/api/bootstrap' + (token ? '?token=' + encodeURIComponent(token) : ''));
  if (!r.data.ok) return showLanding(r.data, token);
  adoptSession(r.data);
  await refresh(true);
  setInterval(poll, 1100);
}
function adoptSession(d) {
  S.session = {token:d.token, player:d.player, name:d.name, admin:!!d.admin, world_id:d.world_id,
    epoch:d.world_epoch ?? d.session?.world_epoch, join_url:d.join_url};
  S.admin = !!d.admin; S.debug.observer = d.player;
}
function showLanding(err, token) {
  $('#statusbar').innerHTML = ''; $('#conn').textContent = '未连接';
  const inviteMode = !!token;
  $('#main').innerHTML = `<section class="panel login"><div class="eyebrow">ORDIVA · WORLD GATE</div><h1>尚未取得这张世界的通行证</h1>
    <p>${inviteMode ? '邀请链接未被当前世界接受，可能已重置、过期或来自另一台 Host。请向 Host 重新取得当前邀请链接。' : '本页面默认从本机 Host 进入。若你从另一台设备访问，请粘贴 Host 给你的邀请链接。'}</p>
    <div class="banner bad">${esc(err.error || '身份不可用')} <span class="mono small">${esc(err.code || '')}</span></div>
    <label class="field">邀请链接或 join token<input id="inviteBox" type="text" placeholder="粘贴完整邀请链接，或 token" value="${inviteMode ? esc(token) : ''}"></label>
    <div class="row end" style="margin-top:12px"><button class="btn ghost" data-out="reload">重新检测本机身份</button><button class="btn primary" data-out="invite">使用邀请进入</button></div>
  </section>`;
  $('#main').addEventListener('click', e => {
    const b = e.target.closest('[data-out]'); if (!b) return;
    if (b.dataset.out === 'reload') { location.href = location.pathname; }
    else { let v = $('#inviteBox').value.trim(); try { const u = new URL(v); v = u.searchParams.get('join') || u.searchParams.get('token') || v; } catch (_) {} location.href = location.pathname + '?join=' + encodeURIComponent(v); }
  });
}

async function refresh(renderNow = false) {
  if (!S.session || S.ended) return;
  let q = `world_id=${encodeURIComponent(S.session.world_id)}`;
  if (S.admin && S.debug.enabled) {
    q += '&debug=1&observer=' + encodeURIComponent(S.debug.observer || S.session.player)
      + '&full_vision=' + (S.debug.full_vision ? 1 : 0) + '&full_intel=' + (S.debug.full_intel ? 1 : 0)
      + '&hide_tick=' + (S.debug.hide_tick ? 1 : 0);
  }
  const r = await api('/api/state?' + q);
  if (r.status === 409) return endWorld(r.data);
  if (!r.data.ok) { $('#conn').textContent = '连接失败：' + (r.data.error || r.status); return; }
  S.view = r.data.view; S.admin = !!r.data.admin;
  if (r.data.world_epoch !== undefined) S.session.epoch = r.data.world_epoch;
  if (S.admin) {
    if (r.data.model) { S.model = r.data.model; S.modelLoaded = true; }
    if (r.data.archives) S.archives = r.data.archives;
    if (S.tab === 'cards' || S.strategyTab === 'editor') { await refreshDiag(); }
    if (!S.modelLoaded) await refreshModel();
  }
  if (renderNow || canAutoRender()) render();
}
function canAutoRender() {
  if (!$('#modal').hidden) return false;
  const a = document.activeElement;
  if (a && a.closest('#main') && ['INPUT','TEXTAREA','SELECT'].includes(a.tagName)) return false;
  // The tutorial banner keeps its open state in S across renders, so it does
  // not need to pause live updates (unlike other expanded details panels).
  if ($('#main details[open]:not(.banner)')) return false;
  return true;
}
async function refreshModel() {
  if (!S.admin) return;
  const r = await api('/api/model/status');
  if (r.data.ok) { S.model = r.data.model || r.data; S.modelLoaded = true; }
}
async function refreshDiag() {
  if (!S.admin) return;
  const r = await api('/api/admin_debug');
  if (r.data.ok) { S.diag = r.data.world || r.data; S.diagAt = Date.now(); if (r.data.model) S.model = r.data.model; }
}
async function poll() {
  if (S.ended || S.busy || S.polling || document.hidden) return;
  S.polling = true;
  try {
    await refresh(false);
    if (S.admin && S.tab === 'cards' && Date.now() - S.modelAt > 4000) { S.modelAt = Date.now(); await refreshModel(); if (canAutoRender()) render(); }
    if (S.admin && S.debug.enabled && Date.now() - S.diagAt > 4000 && canAutoRender()) { await refreshDiag(); render(); }
  } finally { S.polling = false; }
}
function endWorld(d) {
  if (S.ended) return; S.ended = true; $('#conn').textContent = '世界已更换';
  openModal(`<h2>这张世界已经结束</h2><p>Host 重置了演练或载入了另一份存档。你的旧页面不能再向新世界写入命令；这避免把一个世界的指令误发到另一个世界。</p>
    <p class="mono small">${esc(d.code || 'world-ended')} · ${esc(d.error || '')}</p>
    <div class="row end"><button class="btn primary" id="reloadEnded">返回当前世界</button></div>`);
  $('#reloadEnded').onclick = () => { location.href = location.pathname; };
}

function render() {
  if (!S.view) return;
  renderChrome(); renderMain();
}
function renderChrome() {
  const v = S.view, sv = v.server || {};
  const tabs = [['world','世界总览'],['cards','卡牌与模型'],['resources','资源与配方']];
  if (S.admin) tabs.push(['debug','DEBUG / T4']);
  $('#nav').innerHTML = tabs.map(([id,label]) => `<button class="navlink ${S.tab === id ? 'active' : ''}" data-tab="${id}">${label}</button>`).join('');
  const pres = sv.presence || {};
  $('#identity').innerHTML = `<span class="avatar">${esc((S.session.name || '?').slice(0,1))}</span><span><b>${esc(S.session.name)}</b> · ${S.admin ? 'Host / 玩家 A' : '玩家 B'}${S.session.token ? ` <span class="badge">${S.admin ? '本机管理员' : '邀请访客'}</span>` : ''}</span>
    <span class="${pres.owner?.online ? 'presence on' : 'presence'}"><i></i>${esc((v.players.find(p => p.id === 'owner') || {}).name || '玩家 A')}</span>
    <span class="${pres.rival?.online ? 'presence on' : 'presence'}"><i></i>${esc((v.players.find(p => p.id === 'rival') || {}).name || '玩家 B')}${!v.players.some(p => p.id === 'rival') ? '（未入席）' : ''}</span>`;
  const host = v.host || {};
  const obs = S.admin && S.debug.enabled ? `<span class="badge violet">DEBUG · 观察 ${esc(S.debug.observer || S.session.player)}</span>` : '';
  const autoLabel = sv.auto ? `自动运行 ${sv.interval || 1}s` : '自动运行关闭';
  const quota = host.quota != null ? `<span class="metric">Host 模型额度 <b>${host.quota}</b> / ${host.max}</span>` : '';
  let controls = '';
  if (S.admin) controls = `<button class="btn sm ${sv.auto ? 'teal' : 'ghost'}" data-act="auto" data-enabled="${sv.auto ? 0 : 1}">${sv.auto ? '暂停自动' : '开始自动'}</button>`;
  $('#statusbar').innerHTML = `<span class="metric">世界 <b>${esc(modeName(v.mode))}</b></span><span class="metric">Tick <b>${v.tick}</b></span>
    <span class="metric">${esc(autoLabel)}</span>${quota}${obs}<span class="spacer"></span>${controls}`;
  $('#conn').textContent = S.ended ? '世界已更换' : `在线 · 已同步 tick ${v.tick}`;
}

function renderMain() {
  const map = {world:renderWorld, cards:renderCards, resources:renderResources, debug:renderDebug};
  const main = $('#main');
  const inspector = main.querySelector('.inspector');
  const inspectorScroll = inspector ? inspector.scrollTop : null;
  main.innerHTML = (map[S.tab] || renderWorld)();
  bindInputs();
  // Replacing the world view must not throw the reader back to the top of
  // the inspector after polling, a map click, or an action receipt.
  const nextInspector = main.querySelector('.inspector');
  if (nextInspector && inspectorScroll !== null) nextInspector.scrollTop = inspectorScroll;
}

/* ------------------------------- shared fragments ----------------------- */
function errorBlock(err) { return err ? `<div class="error-text">${esc(err)}</div>` : ''; }
function unitCardName(u) { return u.card ? `${esc(u.card.name)} <span class="mono muted">v${u.card.version}</span>` : '<span class="muted">未装载卡牌</span>'; }
function cargoChips(cargo) {
  const e = Object.entries(cargo || {}).filter(([,q]) => Number(q) !== 0);
  return e.length ? e.map(([k,q]) => `<span class="chip">${esc(k)} × ${esc(q)}</span>`).join('') : '<span class="muted small">空</span>';
}
function badgesForStatus(r) { return r.ok ? '<span class="badge good">成功</span>' : `<span class="badge bad">${esc(r.code || '失败')}</span>`; }
function selectedCellKey() { return S.selected?.kind === 'cell' ? S.selected.x + ',' + S.selected.y : ''; }
function entitiesAt(v, x, y) {
  const out = [];
  for (const u of Object.values(v.units || {})) if (u.x === x && u.y === y) out.push({kind:'unit', id:u.id, data:u});
  for (const t of Object.values(v.t3s || {})) if (t.x === x && t.y === y) out.push({kind:'t3', id:t.id, data:t});
  for (const s of v.sources || []) if (s.visible && s.x === x && s.y === y) out.push({kind:'source', id:s.id, data:s});
  if (v.t4 && v.t4.x === x && v.t4.y === y) out.push({kind:'t4', id:v.t4.id, data:v.t4});
  return out;
}
function entityDot(e) {
  const d = e.data, cl = e.kind === 'unit' ? ('unit ' + (d.owner === 'owner' ? 'owner' : 'rival')) : e.kind;
  const sel = S.selected?.kind === e.kind && S.selected?.id === e.id ? ' selected-dot' : '';
  const label = e.kind === 'unit' ? kindName(d.kind)[0] : e.kind === 't3' ? '核' : e.kind === 'source' ? '源' : 'T4';
  const tip = e.kind === 'unit' ? `${d.name} · ${kindName(d.kind)} · ${pName(d.owner)}` : e.kind === 't3' ? `${d.name} · ${pName(d.owner)}` : d.name;
  return `<span class="ent-dot ${cl}${sel}" data-select="${e.kind}:${esc(e.id)}" title="${esc(tip)}">${label}</span>`;
}

/* ------------------------------- world ---------------------------------- */
function renderWorld() {
  const v = S.view;
  const layerDefs = (v.variables || []).filter(x => x.scope === 'cell' && x.layer !== false && x.name !== 'tick');
  if (S.layer !== '__overview' && !layerDefs.some(x => 'var:' + x.name === S.layer)) S.layer = '__overview';
  const curVar = layerDefs.find(x => 'var:' + x.name === S.layer);
  const hero = `<div class="hero"><div><div class="eyebrow">WORLD OVERVIEW · 权威状态</div><h1>${esc(v.title || 'Ordiva')}</h1>
    <p>${esc(v.world_id)} · ${esc(modeName(v.mode))}。地图只显示当前身份可见的内容；数值来自同一世界引擎，不是独立的界面库存。</p></div>
    ${S.admin ? `<div class="toolbar"><button class="btn sm" data-act="tick" data-count="1">推进 +1</button><button class="btn sm" data-act="tick" data-count="5">+5</button><button class="btn sm" data-act="tick" data-count="10">+10</button><button class="btn sm ghost" data-act="resetPrompt">重置演练…</button></div>` : ''}
  </div>`;
  const tut = (v.mode === 'tutorial' || v.mode === 'blank') && (v.tutorial_steps || []).length ? `<details class="banner"${S.tutorialOpen ? ' open' : ''}><summary>引导路线 · ${v.tutorial_steps.length} 步（展开查看）</summary>
    <div class="tut-grid">${v.tutorial_steps.map(s => `<div class="tut-item"><b>${esc(s.step)} · ${esc(s.title)}</b>${esc(s.hint)}</div>`).join('')}</div></details>` : '';
  let stats = '';
  if (curVar) {
    const vals = (v.visible || []).map(k => v.cells[k]?.variables).filter(x => x && Object.prototype.hasOwnProperty.call(x, curVar.name)).map(x => x[curVar.name]);
    const num = vals.filter(x => typeof x === 'number' && !Number.isNaN(x));
    const truthy = vals.filter(Boolean).length;
    stats = `<div class="layer-stats"><span class="layer-stat">已观察格<b>${vals.length}</b></span>${num.length ? `<span class="layer-stat">已知值合计（仅观察）<b>${num.reduce((a,b) => a + b, 0)}</b></span>` : `<span class="layer-stat">真/非空<b>${truthy}</b></span>`}
      <span class="layer-stat">默认 ${esc(curVar.default)}</span><span class="layer-stat">定义域 [${esc(curVar.lo)}, ${esc(curVar.hi)})</span><span class="layer-stat">视野外格 ${Math.max(0, v.grid.w * v.grid.h - (v.visible || []).length)} 不计入</span></div>`;
  }
  const layerOpts = `<option value="__overview"${S.layer === '__overview' ? ' selected' : ''}>总览 · 实体与地面</option>` + layerDefs.map(d => `<option value="var:${esc(d.name)}"${S.layer === 'var:' + d.name ? ' selected' : ''}>${esc(d.name)} · ${esc(d.description || d.value_kind)}</option>`).join('');
  let gridStyle = `grid-template-columns:repeat(${v.grid.w},minmax(46px,1fr))`;
  let tiles = '';
  for (let y = 0; y < v.grid.h; y++) for (let x = 0; x < v.grid.w; x++) {
    const key = x + ',' + y, cell = v.cells[key], known = !!cell;
    const selCl = S.selected?.kind === 'cell' && S.selected.x === x && S.selected.y === y ? ' selected' : '';
    if (!known) { tiles += `<div class="tile unknown${selCl}" data-cell="${x},${y}" title="视野外 · (${x},${y})">·<span class="coord">${x},${y}</span></div>`; continue; }
    const ents = entitiesAt(v, x, y);
    let vh = '';
    if (curVar) {
      const val = cell.variables?.[curVar.name];
      const isNum = typeof val === 'number' || typeof val === 'boolean';
      vh = `<div class="tval ${isNum && !val ? 'zero' : !isNum ? 'nonnum' : ''}">${isNum ? esc(val) : esc(short(val, 12))}</div>`;
    }
    const gs = Object.entries(cell.ground || {}).filter(([,q]) => Number(q) !== 0).slice(0, 4).map(([k,q]) => `<span class="gchip">${esc(k)} ${esc(q)}</span>`).join('');
    const roomCls = cell.room ? ' room' : '';
    const t4Cls = v.t4 && v.t4.x === x && v.t4.y === y ? ' t4cell' : '';
    const tip = `(${x},${y}) ${cell.terrain || ''}${ents.length ? ' · ' + ents.map(e => e.data.name || e.id).join('、') : ''}`;
    tiles += `<div class="tile known${roomCls}${t4Cls}${selCl}" data-cell="${x},${y}" title="${esc(tip)}" style="grid-column:${x + 1};grid-row:${y + 1}"><span class="coord">${x},${y}</span>${vh}
      <div class="ents">${ents.map(entityDot).join('')}</div>${S.layer === '__overview' && gs ? `<div class="ground">${gs}</div>` : ''}</div>`;
  }
  const map = `<section class="panel map-panel"><div class="map-toolbar"><span class="layer-label">观察图层 <select id="layerSel" aria-label="选择观察图层">${layerOpts}</select></span>
    <span class="muted small">${curVar ? esc(curVar.description || '') : '点击地图格查看地面、变量与实体；点标记选对象。'}</span></div>${stats}
    <div class="map-wrap"><div class="map" style="${esc(gridStyle)}">${tiles}</div></div>
    <div class="legend"><span><i></i>视野外/空格</span><span><i style="background:#243830"></i>房间内可见格</span><span><i class="gold"></i>你的对象</span><span><i class="teal"></i>生产核心 T3</span><span><i class="red"></i>T4 本体 / 对方</span><span>· 点实体小标记可直接选中 ·</span></div></section>`;
  const roster = renderRoster(v);
  const feed = `<section class="panel"><div class="panel-head"><h2>世界回声 <span class="muted small" style="font-family:var(--sans);font-weight:400">最近事件 · 新→旧</span></h2><span class="muted small">公开事件 + 属于你的私密结果</span></div>
    <div class="feed">${(v.events || []).slice(-45).reverse().map(e => `<div class="feed-item"><span class="tick">t${esc(e.tick)}</span><p><span class="kind">${esc(e.kind)}</span>${esc(e.message)}</p></div>`).join('') || '<span class="muted">还没有事件。</span>'}</div></section>`;
  return hero + tut + `<div class="world-layout"><div>${map}${roster}${feed}</div><aside class="panel inspector">${renderInspector(v)}</aside></div>`;
}

function renderRoster(v) {
  const us = Object.values(v.units || {}).filter(u => u.owner === v.player);
  const ts = Object.values(v.t3s || {}).filter(t => t.owner === v.player);
  const cards = us.map(u => `<div class="roster-card${S.selected?.kind === 'unit' && S.selected.id === u.id ? ' selected' : ''}" data-select="unit:${esc(u.id)}">
      <div class="rhead"><b>${esc(u.name)} <span class="mono muted">${esc(u.id)}</span></b><span class="badge ${u.alive ? 'good' : 'bad'}">${esc(kindName(u.kind))} · ${u.alive ? '在场' : '已倒下'}</span></div>
      <div class="roster-meta"><span>位置 (${u.x},${u.y})</span><span>钱包 <b class="gold">${u.wallet}</b></span><span>货物 ${Object.values(u.cargo || {}).reduce((a,b) => a + Number(b), 0)}</span>${u.movable ? `<span>意图 ${esc(u.intent || '—')}</span>` : '<span>建筑不可移动'}</div>
      <div class="muted small" style="margin-top:4px">${unitCardName(u)}</div>${u.last_error ? `<div class="error-text">${esc(u.last_error)}</div>` : ''}</div>`).join('');
  const tc = ts.map(t => `<div class="roster-card${S.selected?.kind === 't3' && S.selected.id === t.id ? ' selected' : ''}" data-select="t3:${esc(t.id)}">
      <div class="rhead"><b>${esc(t.name)} <span class="mono muted">${esc(t.id)}</span></b><span class="badge ${t.active && !t.disabled ? 'good' : 'bad'}">T3 · ${t.active && !t.disabled ? '清醒' : '失能'}</span></div>
      <div class="roster-meta"><span>位置 (${t.x},${t.y})</span><span>核心地面 <b class="gold">${t.core_credit ?? '—'}</b></span><span>防御专户 ${t.account ?? '—'}</span><span>防御 ${t.defense_active ? '生效' : t.defense_enabled ? '未生效' : '关闭'}</span><span>库存政策 ${esc(t.policy?.inventory || t.inventory || 'open')}</span></div>${t.last_error || t.disabled_reason || t.defense_reason ? `<div class="error-text">${esc(t.last_error || t.disabled_reason || t.defense_reason)}</div>` : ''}</div>`).join('');
  return `<section class="panel roster"><div class="panel-head"><h2>你的行动名册</h2><span class="muted small">点击卡片 → 在右侧查看详情、下令或续款</span></div>
    <div class="section-label">T3 · 生产核心</div>${tc || '<span class="muted small">没有你自己的 T3。</span>'}
    <div class="section-label">T2 · 单位与建筑</div>${cards || '<span class="muted small">还没有 T2。选中 T3 生产第一台，或进入空白练习从建造开始。</span>'}
  </section>`;
}

function renderInspector(v) {
  const s = S.selected;
  if (!s) {
    const own = (v.events || []).slice(-1)[0];
    return `<div class="eyebrow" style="color:var(--gold);font:10px var(--mono);letter-spacing:.15em">INSPECTOR</div><h2>选择一处，开始观察</h2>
      <p class="muted small">点地图格查看它的地面库存与变量；点地图上的小标或下方名册选中单位 / T3。选中对象后，这里会出现与它权限相符的操作。</p>
      <hr class="sep"><div class="section-label">当前世界</div><dl class="kv"><dt>规则</dt><dd>v1.2 · 单一引擎</dd><dt>模式</dt><dd>${esc(modeName(v.mode))}</dd><dt>时钟</dt><dd>tick ${v.tick}</dd><dt>视野内格</dt><dd>${(v.visible || []).length} / ${v.grid.w * v.grid.h}</dd><dt>你的 Host 额度</dt><dd>${v.host?.quota} / ${v.host?.max}</dd></dl>
      ${own ? `<div class="section-label">最近一条回声</div><p class="small muted">${esc(own.message)}</p>` : ''}`;
  }
  if (s.kind === 'cell') return renderCellInspector(v, s.x, s.y);
  if (s.kind === 'unit') { const u = v.units?.[s.id]; return u ? renderUnitInspector(v, u) : '<p class="muted">该单位已不在视野或已被移除。</p>'; }
  if (s.kind === 't3') { const t = v.t3s?.[s.id]; return t ? renderT3Inspector(v, t) : '<p class="muted">该 T3 不可见。</p>'; }
  if (s.kind === 'source') { const d = (v.sources || []).find(x => x.id === s.id); return d ? renderSourceInspector(v, d) : '<p class="muted">该来源不可见。</p>'; }
  if (s.kind === 't4') return renderT4Inspector(v);
  return '<p class="muted">未知选择。</p>';
}

function renderCellInspector(v, x, y) {
  const key = x + ',' + y, cell = v.cells[key];
  if (!cell) return `<div class="coords">(${x}, ${y}) · 视野外</div><h2>还没有看到这一格</h2><p class="muted small">视野之外不会显示库存、变量真值或未公开实体，也不能靠界面猜它。</p><hr class="sep"><p class="muted small">已知的视野范围：${(v.visible || []).length} 格。让拥有视野的 T2 移动或提高 T3 视野后，这里才会出现信息。</p>`;
  const ents = entitiesAt(v, x, y);
  const vars = cell.variables || {};
  return `<div class="coords">CELL · (${x}, ${y})</div><h2>${esc(cell.terrain || '已观察格')}</h2><div class="chips"><span class="badge info">${esc(cell.room || '公共区域')}</span><span class="badge">可见</span></div>
    <div class="section-label">地面库存</div><div class="chips">${cargoChips(cell.ground).replaceAll('class="chip"', 'class="chip"')}</div>
    <p class="muted small">地面属于这一格，不属于站在上面的单位。只有实际拿起才进入随身，随身值随单位移动，不能重复计入地面。</p>
    <hr class="sep"><div class="section-label">逐格变量（已获准读取）</div><dl class="kv">${Object.entries(vars).map(([k,val]) => `<dt class="mono">${esc(k)}</dt><dd class="mono">${esc(fmt(val))}</dd>`).join('') || '<dd class="muted">此格未暴露变量。</dd>'}</dl>
    <div class="section-label">此格的实体</div>${ents.map(e => `<button class="btn sm ghost" style="margin:2px" data-select="${e.kind}:${esc(e.id)}">${esc(e.data.name || e.id)} · ${e.kind === 'unit' ? esc(kindName(e.data.kind)) : e.kind.toUpperCase()}</button>`).join('') || '<span class="muted small">没有可见实体。</span>'}
    ${S.admin && S.debug.enabled ? `<div class="action-box"><div class="ab-title">T4 DEBUG · 这些格已成为 T4 写目标</div><div class="hint">到「DEBUG / T4」选择变量并写入；快捷按钮会带好当前格坐标。</div></div>` : ''}`;
}

function renderSourceInspector(v, d) {
  const admin = S.admin && S.debug.enabled;
  return `<div class="coords">SOURCE · (${d.x}, ${d.y})</div><h2>${esc(d.name)}</h2><div class="chips"><span class="badge good">可信来源</span><span class="badge">${esc(d.id)}</span></div>
    <dl class="kv"><dt>当前待采余额</dt><dd><b class="gold">${d.available}</b></dd><dt>周期</dt><dd>每 ${d.period} tick</dd><dt>每次拟发行</dt><dd>${d.issue_amount} credit</dd><dt>累计已发行</dt><dd>${d.cumulative_issued}</dd><dt>我的观测</dt><dd>${(d.observers || []).map(esc).join('、') || '—'}</dd></dl>
    <p class="muted small">采集只拿走这里已经存在的余额，不会凭空印钱。只有 T4 的发放规则能把它增加。</p>
    ${d.visible && admin ? `<div class="action-box"><div class="ab-title">T4 · 来源管理</div><button class="btn sm" data-act="wake_source" data-id="${esc(d.id)}">立即唤醒一次发行</button><div class="hint">这是明确的调试发放，会记入事件与来源账本；仍受资源上界约束。</div></div>` : ''}`;
}

function renderT4Inspector(v) {
  const t = v.t4, admin = S.admin && S.debug.enabled;
  return `<div class="coords">T4 · 世界本体 (${t.x}, ${t.y})</div><h2>${esc(t.name || t.id)}</h2><div class="chips"><span class="badge bad">T4 本体</span><span class="badge ${t.defended ? 'good' : 'warn'}">${t.defended ? '正式防御生效' : '试验撤防'}</span><span class="badge">防守等级 ${t.defense_level ?? '—'}</span></div>
    <p class="muted small">T4 是世界的最高层规则持有者，不是普通玩家单位。普通玩家界面只能读取公开或自己的值；只有授权 Host DEBUG 才能暂时切换观察尺度或写入 T1V。</p>
    ${admin ? `<div class="action-box"><div class="ab-title">T4 DEBUG 可用</div><div class="hint">打开顶部 DEBUG 视图后，可以在「DEBUG / T4」登记变量、资源、配方，检查原始状态与防御测试入口。</div></div>` : ''}`;
}

function renderUnitInspector(v, u) {
  const own = u.owner === v.player;
  const card = u.card;
  let html = `<div class="coords">${u.owner === 'owner' ? '玩家 A' : '玩家 B'} · ${esc(kindName(u.kind))} · ${esc(u.id)}</div><h2>${esc(u.name)} <span class="badge ${u.alive ? 'good' : 'bad'}">${u.alive ? '在场' : '已倒下'}</span></h2>
    <div class="chips"><span class="badge ${u.owner === v.player ? 'warn' : 'bad'}">${esc(pName(u.owner))}</span>${u.movable ? '<span class="badge info">可移动 T2</span>' : '<span class="badge info">不可移动建筑 T2</span>'}<span class="badge">${own ? '你的单位' : '他人 / 可见'}</span></div>
    <dl class="kv"><dt>位置</dt><dd>(${u.x}, ${u.y})</dd>${own ? `<dt>行动钱包</dt><dd><b class="gold">${u.wallet}</b> credit（费用从这里付）</dd><dt>随身容量</dt><dd>${Object.values(u.cargo || {}).reduce((a,b) => a + Number(b), 0)} / ${u.capacity}</dd>` : ''}<dt>生命</dt><dd>${u.hp} / ${u.max_hp}</dd><dt>攻击 / 射程</dt><dd>${u.attack} / ${u.range}</dd><dt>视野</dt><dd>${u.vision}</dd><dt>意图</dt><dd class="mono">${esc(u.intent || '—')}</dd><dt>当前卡牌</dt><dd>${unitCardName(u)}<div class="muted small">${card ? esc(scopeName(card.scope)) + (card.source ? ' · ' + esc(card.source) : '') : ''}</div></dd></dl>
    ${own ? `<div class="section-label">随身货物（独立于地面库存）</div><div class="chips">${cargoChips(u.cargo)}</div>` : ''}${errorBlock(u.last_error || (own ? S.view.events.slice(-1)[0]?.error : ''))}`;
  if (own) {
    html += `<div class="action-box"><div class="ab-title">运行这张卡的一步</div><div class="row"><button class="btn primary sm" data-act="step_unit" data-id="${esc(u.id)}">运行一步</button><button class="btn sm" data-tab="cards">去装配 / 换策略 →</button></div>
      <div class="hint">只执行一次当前匹配规则；成功动作按规则扣钱包 1 credit。本 tick 新装载的卡会拒绝运行，先推进 tick。不推进世界时间，也不会重复扣费。</div>${u.id === 'u.1' && v.mode === 'tutorial' ? '<div class="hint">教程提示：首次须推进 tick 或开始自动运行；观察钱包 8→7、采集 2 后回程 3 格，到核心交付后持续循环。实际数值以当前状态为准。</div>' : ''}</div>`;
    html += `<div class="action-box"><div class="ab-title">从 T3 核心地面库存续款</div><div class="row"><input type="number" min="1" step="1" style="width:90px" data-model="fund.${esc(u.id)}" value="${esc(value('fund.' + u.id, 5))}" aria-label="续款金额"><button class="btn sm" data-act="fund_unit" data-id="${esc(u.id)}">转入行动钱包</button></div><div class="hint">从同格/相邻 T3 的核心地面真实转账到该 T2；另扣 1 行动费，不足会整笔拒绝。防御专户与此余额分离。</div></div>`;
    html += `<div class="action-box"><div class="ab-title">地面 ⇄ 随身</div><div class="formgrid three"><label class="field">资源<input type="text" list="resList" data-model="pick.${esc(u.id)}.resource" value="${esc(value('pick.' + u.id + '.resource', 'credit'))}"></label><label class="field">数量<input type="number" min="1" data-model="pick.${esc(u.id)}.amount" value="${esc(value('pick.' + u.id + '.amount', 1))}"></label><label class="field">方向<select data-model="pick.${esc(u.id)}.dir"><option value="pickup"${value('pick.' + u.id + '.dir', 'pickup') === 'pickup' ? ' selected' : ''}>从当前地面拿起</option><option value="drop"${value('pick.' + u.id + '.dir') === 'drop' ? ' selected' : ''}>放到当前地面</option></select></label></div>
      <div class="row" style="margin-top:6px"><button class="btn sm" data-act="transfer_ground" data-id="${esc(u.id)}">执行库存转移</button></div><div class="hint">可转移已登记资源（credit、wood、stone、plank 及运行时登记的资源）。成功扣 1 credit 行动费；地面/随身与容量逐项校验失败则现场不变。交付至 T3 的 credit 请用上一步自动卡。</div>${stepDatalist()}</div>`;
    const towers = Object.values(v.units || {}).filter(x => x.owner === u.owner && ['tower','vault'].includes(x.kind));
    if (u.movable && towers.length) {
      html += `<div class="action-box"><div class="ab-title">建筑补给 · 相邻交付</div><div class="row"><select data-model="supply.${esc(u.id)}.target" style="flex:1;min-width:120px">${towers.map(t => `<option value="${esc(t.id)}"${value('supply.' + u.id + '.target') === t.id ? ' selected' : ''}>${esc(t.id)} · ${esc(kindName(t.kind))}</option>`).join('')}</select><input style="width:75px" type="number" min="1" data-model="supply.${esc(u.id)}.amount" value="${esc(value('supply.' + u.id + '.amount', 1))}" aria-label="补给数量"></div><div class="row" style="margin-top:6px"><button class="btn sm" data-act="handoff" data-id="${esc(u.id)}">向塔补 credit</button><button class="btn sm" data-act="vault_deposit" data-id="${esc(u.id)}">存入信用库</button><button class="btn sm" data-act="vault_withdraw" data-id="${esc(u.id)}">从信用库提取</button></div><div class="hint">必须正交相邻且无遮挡；每次成功扣行动钱包 1。塔补款先检查塔的上界，信用库受容量与上界共同约束。</div></div>`;
    }
    html += `<div class="action-box"><div class="ab-title">破坏相邻障碍</div><div class="row"><input type="number" style="width:72px" data-model="break.${esc(u.id)}.x" value="${esc(value('break.' + u.id + '.x', u.x + 1))}" aria-label="障碍 x"><input type="number" style="width:72px" data-model="break.${esc(u.id)}.y" value="${esc(value('break.' + u.id + '.y', u.y))}" aria-label="障碍 y"><button class="btn sm danger" data-act="break" data-id="${esc(u.id)}">破坏该格障碍</button></div><div class="hint">必须是可战斗单位、相邻有自然障碍、行动钱包足够并符合攻击/视野规则。对象卡含攻击规则时也可运行一步自动破障；失败不扣耐久或钱包。</div></div>`;
    if (card?.rules?.length) html += `<details open><summary>当前卡规则（${card.rules.length} 条）与参数</summary><pre>${json(card.rules)}</pre><div class="chips">${Object.entries(card.params || {}).map(([k,val]) => `<span class="chip">${esc(k)} = ${esc(fmt(val))}</span>`).join('')}</div></details>`;
  } else if (u.owner === 'rival') {
    html += `<div class="action-box"><div class="ab-title">对方单位</div><div class="hint">只能读取公开位置、生命与可见卡牌等字段。切换为玩家 B 的 DEBUG 观察可用同一画面检查权限可见性；实际下令仍须该玩家自己的会话。</div></div>`;
  }
  return html;
}
function stepDatalist() { return `<datalist id="resList">${Object.keys(S.view.resources || {}).map(k => `<option value="${esc(k)}">${esc(S.view.resources[k].display || '')}</option>`).join('')}</datalist>`; }

function renderT3Inspector(v, t) {
  const own = t.owner === v.player, adminDebug = S.admin && S.debug.enabled;
  let html = `<div class="coords">T3 · 生产核心 · ${esc(t.id)}</div><h2>${esc(t.name)} <span class="badge ${t.active && !t.disabled ? 'good' : 'bad'}">${t.active && !t.disabled ? '活动' : '失能'}</span></h2><div class="chips"><span class="badge warn">${esc(pName(t.owner))}</span><span class="badge">控制房 ${esc(t.id)}</span></div>
    <dl class="kv"><dt>位置</dt><dd>(${t.x}, ${t.y})</dd><dt>生命</dt><dd>${t.hp} / ${t.max_hp}</dd><dt>视野</dt><dd>${t.vision}</dd><dt>防御专户</dt><dd><b class="gold">${t.account ?? '—'}</b> credit</dd><dt>防御开关</dt><dd>${t.defense_enabled ? '已开启' : '关闭'} · 本期${t.defense_active ? '生效（已付维护费）' : '未生效'}</dd><dt>库存政策</dt><dd class="mono">${esc(t.policy?.inventory || t.inventory || 'open')}</dd><dt>控制槽</dt><dd>${esc(t.control_slot || '空闲')}</dd><dt>T3 任务卡</dt><dd>${t.loaded_card ? esc(t.loaded_card.name || t.loaded_card.id) : '<span class="muted">未装载</span>'}</dd></dl>${errorBlock(t.last_error || t.disabled_reason || t.defense_reason)}`;
  if (!own) return html + `<div class="hint muted small" style="margin-top:8px">这是其他玩家的 T3，只能查看公开字段。</div>`;
  const ground = v.cells[t.x + ',' + t.y]?.ground || {};
  html += `<div class="section-label">生产点地面（在此交付原辅料与制造扣费）</div><div class="chips">${cargoChips(ground)}</div>`;
  html += `<div class="action-box"><div class="ab-title">房间规则</div><div class="row"><button class="btn sm teal" data-act="step_t3" data-id="${esc(t.id)}">T3 运行一步</button><button class="btn sm" data-tab="cards">装载 T3 卡</button></div><div class="hint">T3 只能执行 T3 卡、在自身房间内布置 / 观察 / 管理库存；T2 卡不能冒充 T3。真实动作仍按规则扣费，纯 wait 免费。</div></div>`;
  html += `<div class="action-box"><div class="ab-title">防线与充款</div><div class="row"><input style="width:86px" type="number" min="1" data-model="defense.${esc(t.id)}.amount" value="${esc(value('defense.' + t.id + '.amount', 5))}" aria-label="防御充值金额"><button class="btn sm" data-act="fund_defense" data-id="${esc(t.id)}">充入防御专户</button></div>
    <div class="row" style="margin-top:6px"><button class="btn sm ${t.defense_enabled ? 'danger' : 'teal'}" data-act="set_defense" data-id="${esc(t.id)}" data-enabled="${t.defense_enabled ? 0 : 1}">${t.defense_enabled ? '关闭防御' : '开启并拦截'}</button><label class="check"><input type="checkbox" data-model="defense.${esc(t.id)}.intercept"${checked('defense.' + t.id + '.intercept', true) ? ' checked' : ''}>同时启用拦截</label></div><div class="hint">持续防御从核心防御专户按期扣费，不足则当期失效并写明原因。正式 T4 防守时普通 T1 不能靠本地写改 T4 专属本体变量；失败日志进入世界回声。</div></div>`;
  html += `<div class="action-box"><div class="ab-title">库存政策与白名单</div><div class="row"><select style="width:auto;flex:1" data-model="policy.${esc(t.id)}"><option value="open"${value('policy.' + t.id, t.policy?.inventory || 'open') === 'open' ? ' selected' : ''}>open · 开放合理交付</option><option value="blocked"${value('policy.' + t.id) === 'blocked' ? ' selected' : ''}>blocked · 拒绝除非白名单</option><option value="whitelist"${value('policy.' + t.id) === 'whitelist' ? ' selected' : ''}>whitelist · 仅白名单</option></select><button class="btn sm" data-act="inventory_policy" data-id="${esc(t.id)}">应用政策</button></div>
    <div class="formgrid three" style="margin-top:7px"><label class="field">主体 actor<input type="text" data-model="wl.${esc(t.id)}.target" value="${esc(value('wl.' + t.id + '.target', ''))}" placeholder="如 u.2"></label><label class="field">动作 action<input type="text" data-model="wl.${esc(t.id)}.action" value="${esc(value('wl.' + t.id + '.action', 'deliver'))}"></label><label class="field">目标 target<input type="text" data-model="wl.${esc(t.id)}.entry" value="${esc(value('wl.' + t.id + '.entry', t.id))}"></label></div><div class="row" style="margin-top:6px"><button class="btn sm" data-act="whitelist_add" data-id="${esc(t.id)}">添加白名单</button><button class="btn sm danger" data-act="whitelist_remove" data-id="${esc(t.id)}">移除</button></div><div class="hint">白名单至少限定主体、动作与目标，不会仅凭命名“交付”换到任意写权限。现有条目：${esc(JSON.stringify(t.policy?.whitelist || []))}</div></div>`;
  const t2cards = (v.cards || []).filter(c => c.scope === 'T2');
  const kind = value('prod.kind', 'collector');
  const defx = t.x + 1, defy = t.y;
  html += `<div class="action-box"><div class="ab-title">生产并装载一台 T2</div><div class="formgrid three"><label class="field">类型<select data-model="prod.kind">${['collector','raider','guardian','wall','tower','vault'].map(k => `<option value="${k}"${kind === k ? ' selected' : ''}>${kindName(k)}</option>`).join('')}</select></label><label class="field">出生格 x<input type="number" data-model="prod.x.${esc(t.id)}" value="${esc(value('prod.x.' + t.id, defx))}"></label><label class="field">出生格 y<input type="number" data-model="prod.y.${esc(t.id)}" value="${esc(value('prod.y.' + t.id, defy))}"></label><label class="field full">装载卡牌<select data-model="prod.card.${esc(t.id)}"><option value="">使用该类型默认 T2 卡</option>${t2cards.map(c => `<option value="${esc(c.id)}@${c.version}"${value('prod.card.' + t.id) === c.id + '@' + c.version ? ' selected' : ''}>${esc(c.name)} · v${c.version} · ${esc(c.id)}</option>`).join('')}</select></label><label class="field">启动转账（新单位钱包）<input type="number" min="0" data-model="prod.start.${esc(t.id)}" value="${esc(value('prod.start.' + t.id, 8))}"></label></div>
    <div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="produce" data-id="${esc(t.id)}">生产并装载</button></div><div class="hint">整笔原子结算：地面须够「造价 + 1 行动费 + 启动转账」；新单位占一个空格，不能是自然障碍或已有单位。Host 另扣 L=1 模型额度。价格：采集员 60 / 袭击者 76 / 守卫 68 / 墙 38 / 塔 74 / 信用库 58。启动资金是真实转给新 T2 的 credit，不含在造价里，失败不扣。</div></div>`;
  return html;
}

/* ------------------------------- cards / LLM ----------------------------- */
function renderCards() {
  const v = S.view;
  const sub = S.strategyTab;
  const hero = `<div class="hero"><div><div class="eyebrow">STRATEGY WORKSHOP</div><h1>让规则学会你的意图</h1><p>先用无需凭据的模拟模型把自然语言变成可校验、可执行的采集卡；Host 还可选择已配置的真实模型。生成、装载、运行三种费用分开记账。</p></div></div>`;
  const tabs = `<div class="tabs">${[['llm','自然语言 → 策略'],['library','卡牌库'],['editor','组合 · 改版 · 恢复']].map(([id,l]) => `<button class="btn sm ${sub === id ? 'active' : ''}" data-stab="${id}">${l}</button>`).join('')}</div>`;
  return hero + tabs + (sub === 'llm' ? renderLLM(v) : sub === 'editor' ? renderEditor(v) : renderLibrary(v));
}
function renderLibrary(v) {
  const ownUnits = Object.values(v.units || {}).filter(u => u.owner === v.player);
  const ownT3 = Object.values(v.t3s || {}).filter(t => t.owner === v.player);
  let target = '';
  if (S.selected?.kind === 'unit' && v.units?.[S.selected.id]?.owner === v.player) target = S.selected.id;
  else if (S.selected?.kind === 't3' && v.t3s?.[S.selected.id]?.owner === v.player) target = S.selected.id;
  const cards = (v.cards || []).map(c => {
    const isOwn = c.owner && c.owner !== 'public';
    const can = c.scope === 'T2' ? ownUnits.length > 0 : c.scope === 'T3' ? ownT3.length > 0 : false;
    return `<article class="card"><div class="card-head"><div><h3>${esc(c.name)}</h3><div class="mono muted small">${esc(c.id)} · v${c.version}</div></div><div class="row"><span class="badge info">${esc(scopeName(c.scope))}</span><span class="badge ${isOwn ? 'warn' : ''}">${esc(c.source || 'preset')}${isOwn ? ' · ' + esc(pName(c.owner)) : ''}</span></div></div>
      <p class="desc">${esc(c.description || c.nl || '此卡以结构化规则表达，无额外文字说明。')}</p>
      <div class="tag-cloud">${Object.entries(c.params || {}).map(([k,val]) => `<span class="tag">${esc(k)}: ${esc(short(fmt(val), 26))}</span>`).join('') || '<span class="tag">无参数</span>'}</div>
      <div class="card-actions"><button class="btn sm primary" data-act="load_card" data-id="${esc(c.id)}" data-version="${c.version}"${can ? '' : ' disabled'}>${can ? (target ? '装载到所选 ' + esc(target) : '装载到名下适配实体') : '当前身份没有可装载实体'}</button><span class="muted small" style="align-self:center">${c.scope === 'T2' ? `T2 ${ownUnits.length} 个` : c.scope === 'T3' ? `T3 ${ownT3.length} 个` : 'T4 本体'}</span></div>
      <details><summary>查看 ${(c.rules || []).length} 条 DSL 规则与定义</summary><pre class="rules">${json(c.rules || [])}</pre><div class="muted small">${esc(c.nl || '')}</div></details></article>`;
  }).join('');
  return `<div class="banner info">装载会扣当前 Host 的模型额度 L=${v.host?.load_fee ?? 1 ?? 1}（以规则为准），由 engine 校验权限、作用域与装载费；同 tick 新装卡不会立刻运行。切换列表只看到公开卡与自己的私有卡。</div><div class="cards-grid">${cards || '<span class="muted">此世界没有可见卡牌。</span>'}</div>`;
}
function renderLLM(v) {
  const movers = Object.values(v.units || {}).filter(u => u.owner === v.player && u.movable);
  if (!F.llmEntity && movers.length) F.llmEntity = movers[0].id;
  const goal = value('goal', '有 30 就交回生产点，来源空了时有货也先回来');
  const mode = value('mode', 'sim');
  const p = S.plan;
  const gen = S.generated;
  const planHtml = p ? `<div class="action-box"><div class="ab-title">解析预览 · 尚未装载、未扣费</div><dl class="kv"><dt>阈值</dt><dd>${esc(p.threshold ?? p.card?.params?.threshold ?? '—')}</dd><dt>源空回运</dt><dd>${esc(p.empty_return ?? p.card?.params?.empty_return) ? '是' : '否'}</dd><dt>保留量</dt><dd>${esc(p.reserve ?? p.card?.params?.reserve ?? 0)}</dd></dl><details><summary>查看编译的模拟计划</summary><pre>${json(p)}</pre></details></div>` : '';
  const genHtml = gen ? `<div class="action-box"><div class="ab-title">${gen.usage?.charged ? '已生成并装载' : gen.cached !== undefined ? '缓存命中 / 装载结果' : '生成结果'}</div><dl class="kv"><dt>卡牌</dt><dd>${esc(gen.card?.name || '—')} <span class="mono muted">${esc(gen.card?.id || '')} v${esc(gen.card?.version || '')}</span></dd><dt>来源</dt><dd>${esc(gen.card?.source || gen.mode || '—')}</dd><dt>本次用量</dt><dd class="mono">${esc(fmt(gen.usage ?? gen.usage_L ?? gen.cached ?? '见完整回执'))}</dd></dl><details open><summary>完整回执（含费用与装载对象）</summary><pre>${json(gen)}</pre></details></div>` : '';
  const form = `<section class="panel"><div class="panel-head"><h2>用一句话描述决策</h2><span class="badge">结构化 DSL · 不运行模型脚本</span></div>
    <label class="field">目标采集单位<select data-model="llmEntity">${movers.map(u => `<option value="${esc(u.id)}"${value('llmEntity') === u.id ? ' selected' : ''}>${esc(u.name)} · ${esc(u.id)} · 钱包 ${u.wallet}</option>`).join('') || '<option value="">没有可装载的可移动单位</option>'}</select></label>
    <label class="field" style="margin-top:9px">自然语言目标<textarea class="goal" data-model="goal" placeholder="例如：有 30 就交回生产点，来源空了时有货也先回来">${esc(goal)}</textarea></label>
    <div class="radio-row" style="margin-top:9px"><label class="radio-card"><input type="radio" name="llmMode" value="sim" data-model="mode"${mode !== 'real' ? ' checked' : ''}><span><b>模拟模型</b><small>确定性中文解析，无需 API key；不会发起网络请求或产生生成费。</small></span></label>${S.admin ? `<label class="radio-card"><input type="radio" name="llmMode" value="real" data-model="mode"${mode === 'real' ? ' checked' : ''}><span><b>真实 Host 模型</b><small>先试连；调用已配置的 OpenAI 兼容端点。仅 Host 可用，需要明确授权。</small></span></label>` : ''}</div>
    ${S.admin ? `<label class="check" style="margin-top:8px"><input type="checkbox" data-model="authorize"${checked('authorize') ? ' checked' : ''}>我明确授权向已配置端点提交该目标，并同意成功后扣 Host 生成费</label>` : ''}
    <div class="row" style="margin-top:10px"><button class="btn sm" data-act="parse_goal">只解析（免费）</button><button class="btn primary" data-act="generate"${movers.length ? '' : ' disabled'}>${mode === 'real' ? '生成并装载到所选单位' : '模拟生成并装载'}</button><span class="muted small">装载另扣 L=${v.host?.load_fee ?? 1}（若为 1，以引擎回执为准）；首次成功后同句再跑命中缓存，不再扣 G。</span></div>
    ${planHtml}${genHtml}
    <p class="muted small" style="margin-top:9px">支持演示句式：整数阈值 1–500，「<b>有 N 就交回生产点，来源空了时有货也先回来</b>」。真实生成依赖 Host 配置与模型可达；失败会如实显示，不会偷偷换成模拟结果。</p></section>`;
  return `<div class="strategy-layout">${form}<div>${renderModelPanel()}${renderServerInfo(v)}</div></div>`;
}
function renderModelPanel() {
  if (!S.admin) return `<section class="panel"><h2>模型连接</h2><p class="muted small" style="margin-top:8px">你是受邀玩家。可以使用确定性的模拟模型，以及公开／自己的卡牌；真实模型由 Host 管理凭据，不会向玩家页或存档下发 API key。</p></section>`;
  const m = S.model;
  if (!m) return `<section class="panel"><h2>Host 模型连接</h2><p class="muted small">正在读取脱敏状态…</p></section>`;
  const modelBadge = m.generation_verified ? '真实生成已成功' : m.endpoint_reachable ? (m.model_listed ? '端点可达 · 模型在列' : '端点可达 · 模型未在列') : m.checked ? '最近试连失败' : '未试连';
  return `<section class="panel"><div class="panel-head"><h2>Host 模型连接 <span class="badge ${m.endpoint_reachable && m.model_listed ? 'good' : m.checked ? 'bad' : ''}">${modelBadge}</span></h2><button class="btn sm ghost" data-act="model_refresh">刷新</button></div>
    <div class="formgrid"><label class="field">OpenAI 兼容端点<input type="url" data-model="m_endpoint" value="${esc(value('m_endpoint', m.endpoint || 'http://127.0.0.1:8000/v1'))}" placeholder="https://host/v1"></label><label class="field">模型 ID<input type="text" data-model="m_model" value="${esc(value('m_model', m.model || ''))}" placeholder="由端点提供的模型名"></label><label class="field">API Key（仅本次运行内存）<input type="password" autocomplete="off" data-model="m_key" placeholder="${m.api_key_configured ? '已配置 · 留空保持不变' : '未配置 · 输入以设置'}" value=""></label><label class="field">超时（秒）<input type="number" min="1" max="300" data-model="m_timeout" value="${esc(value('m_timeout', m.timeout || 30))}"></label></div>
    <div class="row" style="margin-top:9px"><button class="btn primary sm" data-act="model_config">保存连接</button><button class="btn teal sm" data-act="model_test">连通性测试</button><span class="muted small">${m.api_key_configured ? '凭据已加载（不回显）' : '尚未配置凭据'} · 生成费率 G=${m.generation_fee_L ?? 1} · 装载 L=${m.load_fee_L ?? 1}</span></div>
    ${m.last_error ? `<div class="error-text">${esc(m.last_error)}</div>` : ''}${m.last_check ? `<p class="muted small" style="margin-top:6px">最近试连：${esc(m.last_check)}</p>` : ''}
    <details${m._connected === false ? ' open' : ''}><summary>Host 模型账本（最近 ${(m.ledger || []).length} 笔）与生成记录（最近 ${(m.records || []).length} 条）</summary><pre>${json({ledger:m.ledger || [],records:m.records || []})}</pre></details>
    <p class="muted small" style="margin-top:7px">真实模型是严格可选的：先成功试连，再由 Host 逐次明确授权。端点或网络失败只会报错并保留记录；不会把真实请求伪装成模拟成功。此面板从不显示完整 key。</p></section>`;
}
function renderServerInfo(v) {
  const sv = v.server || {};
  const host = v.host || {};
  return `<section class="panel"><h3>费用与账本说明</h3><dl class="kv"><dt>当前玩家</dt><dd>${esc(S.session.name)} · ${S.admin ? 'Host / 玩家 A' : '玩家 B'}</dd><dt>模型额度</dt><dd>${host.quota} / ${host.max}（Host 另算，不是世界内 credit）</dd><dt>世界 tick</dt><dd>${v.tick}</dd><dt>自动运行</dt><dd>${sv.auto ? '开 ' + (sv.interval || 1) + 's' : '关闭'}</dd><dt>随机种子</dt><dd class="mono">${esc(v.seed ?? v.world_seed ?? '见权威存档')}</dd></dl>
    <p class="muted small" style="margin-top:8px">生成费 G 只在实际成功生成一份新卡时扣一次；每次装载（或生产随带装载）另扣 L；运行已装卡不扣模型额度。失败校验或网络错误扣费规则以 Host 回执和模型记录为准。</p></section>`;
}
function renderEditor(v) {
  const cards = v.cards || [];
  const hasCompose = S.admin || true;
  const selectedIds = Array.isArray(F.composeIds) ? F.composeIds : [];
  const patchCard = value('patchCard', 'preset.collector.composite');
  const patchBase = value('patchBase', '1');
  const patchChanges = value('patchChanges', '{"name":"我的回运策略 v2","params":{"threshold":35,"empty_return":true,"reserve":0}}');
  const compose = `<section class="panel"><h2>组合片段 · 组装自己的卡</h2><p class="muted small" style="margin:7px 0">从公开卡或自己的卡选择片段；可按 Ctrl / Shift 多选。组合只做结构与冲突校验，无生成费；不复制别人的私有卡。装载新卡仍按 L 扣模型额度。</p>
    <label class="field">名称<input type="text" data-model="composeName" value="${esc(value('composeName', '我的复合采集策略'))}"></label>
    <label class="field" style="margin-top:8px">卡片片段（可多选）<select multiple size="9" data-model="composeIds">${cards.map(c => `<option value="${esc(c.id)}@${c.version}"${selectedIds.includes(c.id + '@' + c.version) ? ' selected' : ''}>${esc(c.name)} — ${esc(scopeName(c.scope))} · ${esc(c.id)} v${c.version}</option>`).join('')}</select></label>
    <div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="compose"${hasCompose ? '' : ' disabled'}>校验并发布组合卡</button><span class="muted small">${S.admin ? 'Host / 开发者组合发布' : '发布为你的私有组合卡，仅你与 Host 可见'}</span></div></section>`;
  const patch = S.admin ? `<section class="panel"><h2>复制预设并改版 · Host DEBUG</h2><p class="muted small" style="margin:7px 0">对已有版本进行写时复制。只允许改名称、说明、参数、规则（字段同 DSL）；校验失败不生成新版本、不改旧卡。预设本体保持原样。</p>
    <div class="formgrid"><label class="field">基础卡牌<select data-model="patchCard">${cards.filter(c => c.scope !== 'T4').map(c => `<option value="${esc(c.id)}"${patchCard === c.id ? ' selected' : ''}>${esc(c.name)} · ${esc(c.id)} v${c.version}</option>`).join('')}</select></label><label class="field">基础版本<input type="number" min="1" data-model="patchBase" value="${esc(patchBase)}"></label></div>
    <label class="field" style="margin-top:8px">变更 JSON（params / rules / name / nl）<textarea class="mono" style="min-height:105px" data-model="patchChanges">${esc(patchChanges)}</textarea></label>
    <div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="patch">校验为下一个版本</button><span class="muted small">默认示例把综合采集卡回程阈值改为 35，并保留其它参数。</span></div></section>` : `<section class="panel"><h2>复制改版</h2><p class="muted small" style="margin-top:7px">复制预设并改版是 Host 授权的 DEBUG 编辑能力；普通玩家可用上方组合功能发布自己的私有卡，或使用自然语言生成。</p></section>`;
  const versions = [];
  if (S.admin && S.diag?.card_versions) {
    for (const [cid, arr] of Object.entries(S.diag.card_versions)) {
      if (!Array.isArray(arr) || arr.length < 2) continue;
      const head = arr[arr.length - 1].version;
      versions.push(`<div class="action-box"><div class="row"><b class="mono small grow">${esc(cid)}</b><span class="badge">当前 v${head}</span></div><div class="row" style="margin-top:5px">${arr.map(c => `<button class="btn sm ${c.version === head ? 'ghost' : ''}" data-act="restore_card" data-id="${esc(cid)}" data-version="${c.version}"${c.version === head ? ' disabled' : ''}>${c.version === head ? '当前 v' : '恢复 v'}${c.version}${c.version === head ? '' : ' 为新版本'}</button>`).join('')}</div><div class="muted small">历史版本永久保留；恢复会追加一份旧定义的副本成为新 head，后者的 version 自动递增并留下事件。</div></div>`);
    }
  }
  const restore = S.admin ? `<section class="panel"><h2>历史版本 · 可审计恢复</h2><p class="muted small" style="margin:7px 0">卡片版本只追加、不覆盖。只有存在多版本或可恢复历史时列出。</p>${versions.join('') || '<span class="muted small">还没有任何历史版本。先在左侧创建改版或组合卡，再回来。</span>'}</section>` : '';
  return `<div class="strategy-layout"><div>${compose}${patch}</div><div>${restore}${renderLibrary(v)}</div></div>`;
}

/* ------------------------------- resources ------------------------------ */
function renderResources() {
  const v = S.view;
  const hero = `<div class="hero"><div><div class="eyebrow">MATERIAL ECONOMY</div><h1>资源与配方</h1><p>制造在生产核心所站的格子上结算：输入从该格地面扣，产出回到同一格地面。每次制造或回收都显示投入、产出、登记价值、行动费与额外损耗。</p></div></div>`;
  const resources = Object.entries(v.resources || {}).map(([id, r]) => `<div class="resource-card"><div class="row"><b>${esc(r.display || id)}</b><span class="badge">${esc(id)}</span><span class="tag">价 ${esc(r.unit_value)}</span></div><p class="muted small" style="margin-top:4px">${esc(r.usage || '')}</p><div class="chips"><span class="chip">[${r.lo}, ${r.hi})</span>${r.registered ? '<span class="chip">已登记</span>' : ''}</div><div class="muted small">${esc(r.origin || '')}</div></div>`).join('');
  const recipes = Object.entries(v.recipes || {}).map(([rid, r]) => {
    const ins = Object.entries(r.inputs || {}).map(([k,q]) => `${esc(k)} ×${esc(q)}`).join(' + ') || '无';
    const outs = Object.entries(r.outputs || {}).map(([k,q]) => `${esc(k)} ×${esc(q)}`).join(' + ') || '无';
    const recovery = !!r.recovery;
    return `<div class="recipe-card"><div class="row"><b>${esc(r.name)}</b><span class="badge ${recovery ? 'violet' : 'info'}">${recovery ? '回收' : '制造'} · ${esc(rid)}</span></div><div class="recipe-io"><span>${ins}</span><span class="gold">→</span><span>${outs}</span><span class="muted">· 行动费 ${esc(r.fee)} credit</span></div><p class="muted small">${esc(r.description || '')}</p><div class="row"><input type="number" min="1" style="width:68px" data-model="recipe.${esc(rid)}" value="${esc(value('recipe.' + rid, 1))}" aria-label="批次数量"><button class="btn sm primary" data-act="${recovery ? 'recycle' : 'manufacture'}" data-id="${esc(rid)}">${recovery ? '执行回收' : '执行制造'}</button><button class="btn sm ta" data-act="preview_recipe" data-id="${esc(rid)}">试算价值</button></div></div>`;
  }).join('');
  const t3s = Object.values(v.t3s || {}).filter(t => t.owner === v.player);
  const grounds = Object.entries(v.cells || {}).filter(([k,c]) => Object.keys(c.ground || {}).length).map(([k,c]) => `<tr><td class="mono">${esc(k)}</td><td>${Object.entries(c.ground).map(([r,q]) => `<span class="chip">${esc(r)} × ${esc(q)}</span>`).join(' ')}</td></tr>`).join('') || '<tr><td colspan="2" class="muted">当前视野内没有可见的地面库存。</td></tr>';
  const crafts = t3s.map(t => { const g = v.cells[t.x + ',' + t.y]?.ground || {}; return `<div class="action-box"><b>${esc(t.name)} <span class="mono muted">${esc(t.id)}</span> @ (${t.x},${t.y})</b><div class="chips" style="margin-top:5px">${cargoChips(g)}</div><div class="muted small">上方制造按钮从你的每个 T3 各自所在格结算；若多个 T3，可先返回各核心位置核对库存。</div></div>`; }).join('');
  const ledger = `<div class="table-wrap"><table><thead><tr><th>Tick</th><th>类型</th><th>说明</th></tr></thead><tbody>${(v.ledger || []).slice(-35).reverse().map(x => `<tr><td>${esc(x.tick)}</td><td>${esc(x.kind || '')}</td><td>${esc(x.message || JSON.stringify(x))}</td></tr>`).join('') || '<tr><td colspan="3" class="muted">暂无账本条目。</td></tr>'}</tbody></table></div>`;
  return hero + `<section class="panel"><h2>已登记资源 <span class="muted small">${Object.keys(v.resources || {}).length} 种</span></h2><div class="cards-grid" style="margin-top:10px">${resources}</div></section>
    <section class="panel"><div class="panel-head"><h2>配方 <span class="muted small">制造与回收是两类入口</span></h2><span class="muted small">先看「试算价值」再执行；失败不扣任何材料或费用。</span></div><div class="cards-grid">${recipes}</div>${crafts || '<p class="muted small">没有你自己的 T3，暂时不能制造。</p>'}</section>
    <div class="strategy-layout"><section class="panel"><h2>可见地面库存</h2><div class="table-wrap" style="margin-top:8px"><table><thead><tr><th>格子</th><th>地面</th></tr></thead><tbody>${grounds}</tbody></table></div><p class="muted small" style="margin-top:7px">房间总库存只是只读汇总；生产、制造与消费只认指定地点的地面余额，不会隔着房间远程扣材料。</p></section>
    <section class="panel"><h2>世界账本</h2><div style="margin-top:8px">${ledger}</div></section></div>`;
}

/* ------------------------------- debug --------------------------------- */
function renderDebug() {
  const v = S.view;
  if (!S.admin) return `<section class="panel"><h2>DEBUG / T4 仅限 Host</h2><p class="muted small">此页只对拥有 owner 身份的 Host 开放；API 还会再次校验 token 与身份，不依赖界面隐藏。</p></section>`;
  const d = S.debug, admin = S.diag;
  const rawDiag = admin ? admin : '<p class="muted small">正在收集 Host 诊断视图…</p>';
  const varDefs = (v.variables || []).filter(x => x.tier === 'T1' && x.scope === 'cell');
  const selVar = value('t4var', varDefs[0]?.id || '');
  const sel = S.selected?.kind === 'cell' ? [S.selected.x, S.selected.y] : null;
  const sourceOpts = (v.sources || []).map(s => `<option value="${esc(s.id)}"${value('wakeSource', 'source.alpha') === s.id ? ' selected' : ''}>${esc(s.name)} (${esc(s.id)})</option>`).join('');
  const archives = (S.archives || []).map(a => typeof a === 'string' ? a : a.name || a.filename || '');
  const top = `<div class="hero"><div><div class="eyebrow">HOST / T4 OBSERVATORY</div><h1>看见系统，而不仅是角色</h1><p>这是 Host 专属的授权 DEBUG 台。普通玩家永远看不到此页；所有写操作都会留下事件。防御正式生效时，普通 T1 不能借此获得 T4 写权。</p></div></div>`;
  const viewPanel = `<section class="panel debug"><div class="debug-title">观察视角与 T4 可见性</div><div class="row" style="margin-top:8px"><label class="check"><input type="checkbox" data-model="dbgEnabled"${d.enabled || checked('dbgEnabled') ? ' checked' : ''}>启用 DEBUG 视角</label><label class="check"><input type="checkbox" data-model="dbgVision"${d.full_vision || checked('dbgVision') ? ' checked' : ''}>T4 全域视野</label><label class="check"><input type="checkbox" data-model="dbgIntel"${d.full_intel || checked('dbgIntel') ? ' checked' : ''}>全情报（含不可读变量）</label><label class="check"><input type="checkbox" data-model="dbgHide"${d.hide_tick || checked('dbgHide') ? ' checked' : ''}>隐藏 tick（脱敏展示测试）</label></div>
    <div class="row" style="margin-top:8px"><label class="field" style="max-width:180px">观察身份<select data-model="dbgObserver"><option value="owner"${(d.observer || 'owner') === 'owner' ? ' selected' : ''}>玩家 A · owner</option>${(v.server?.players || []).some(p => p.id === 'rival') ? `<option value="rival"${d.observer === 'rival' ? ' selected' : ''}>玩家 B · rival</option>` : ''}</select></label><button class="btn sm teal" data-act="debug_apply">应用观察视角</button><span class="muted small">${d.enabled ? 'DEBUG 已开启：地图与事件按所选身份/' + (d.full_vision ? '全域视野' : '受限视野') + '呈现。' : '当前为普通视图。勾选后点应用才会请求带能力的视图。'}</span></div><p class="muted small" style="margin-top:7px">DEBUG 模式是 Host 的观察与试验授权，不改变角色所有权检查。隐藏 tick 只影响展示视图，引擎真实时钟与费用不变。</p></section>`;
  const variableForm = `<section class="panel"><h2>运行时登记变量 · 动态图层</h2><p class="muted small" style="margin:7px 0">登记后，该变量的逐格定义即刻出现在地图「观察图层」下拉。默认值只是声明默认，不等于已发行库存；用下方 T4 写入改变个别格。</p><div class="formgrid three"><label class="field">变量名<input type="text" data-model="rv_name" value="${esc(value('rv_name', 'wood_stock'))}" placeholder="字母开头，如 wood_stock"></label><label class="field">类型<select data-model="rv_kind"><option value="int"${value('rv_kind', 'int') === 'int' ? ' selected' : ''}>int 整数</option><option value="bool">bool 布尔</option><option value="str">str 文本</option></select></label><label class="field">默认值<input type="text" data-model="rv_default" value="${esc(value('rv_default', '0'))}"></label><label class="field">下界 lo<input type="number" data-model="rv_lo" value="${esc(value('rv_lo', 0))}"></label><label class="field">上界 hi（不含）<input type="number" data-model="rv_hi" value="${esc(value('rv_hi', 100))}"></label><label class="field">谁可本地写<select data-model="rv_writable"><option value="local_t1"${value('rv_writable','local_t1') === 'local_t1' ? ' selected' : ''}>local_t1 · 同格 T1</option><option value="dev">dev · 仅 T4/开发</option></select></label><label class="field full">用途说明<input type="text" data-model="rv_desc" value="${esc(value('rv_desc', '动态库存观察层，由 T4 与本地动作维护'))}"></label></div><div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="register_variable">登记 T1 变量</button><span class="muted small">注册不是赋库存；未经写入的已知格按声明默认值显示。</span></div></section>`;
  const resForm = `<section class="panel"><h2>登记资源与单位价值</h2><div class="formgrid three"><label class="field">资源 id<input type="text" data-model="rr_name" value="${esc(value('rr_name', 'crystal'))}"></label><label class="field">显示名<input type="text" data-model="rr_display" value="${esc(value('rr_display', '晶石'))}"></label><label class="field">登记价值 / 单位<input type="text" data-model="rr_value" value="${esc(value('rr_value', '12'))}"></label><label class="field">下界 lo<input type="number" data-model="rr_lo" value="${esc(value('rr_lo', 0))}"></label><label class="field">上界 hi（不含）<input type="number" data-model="rr_hi" value="${esc(value('rr_hi', 100000))}"></label><label class="field">用途<input type="text" data-model="rr_usage" value="${esc(value('rr_usage', '运行时登记的实验资源'))}"></label></div><div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="register_resource">登记资源</button><span class="muted small">新资源初始库存为 0；登记不会印出库存。上界不包含 hi，写超界整笔拒绝。</span></div></section>`;
  const recipeForm = `<section class="panel"><h2>登记配方</h2><div class="formgrid three"><label class="field">配方 id<input type="text" data-model="rc_id" value="${esc(value('rc_id', 'r.crystal'))}"></label><label class="field">名称<input type="text" data-model="rc_name" value="${esc(value('rc_name', '木材结晶'))}"></label><label class="field">行动费 credit<input type="number" data-model="rc_fee" value="${esc(value('rc_fee', 1))}"></label><label class="field full">投入 JSON<input type="text" class="mono" data-model="rc_inputs" value="${esc(value('rc_inputs', '{"wood":2}'))}"></label><label class="field full">产出 JSON<input type="text" class="mono" data-model="rc_outputs" value="${esc(value('rc_outputs', '{"crystal":1}'))}"></label><label class="field">额外损耗<input type="text" data-model="rc_loss" value="${esc(value('rc_loss', '0'))}"></label><label class="field">说明<input type="text" data-model="rc_desc" value="${esc(value('rc_desc', '运行时登记的制造配方'))}"></label><label class="check"><input type="checkbox" data-model="rc_recovery"${checked('rc_recovery') ? ' checked' : ''}>回收配方</label></div><div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="register_recipe">登记配方</button><span class="muted small">JSON 只解析为输入/产出映射；不允许可执行脚本。校验失败整笔不改定义。</span></div></section>`;
  const bounds = `<section class="panel"><h2>调整资源上界 · 验证失败整笔回退</h2><div class="formgrid three"><label class="field">资源<select data-model="boundRes">${Object.keys(v.resources || {}).map(k => `<option value="${esc(k)}"${value('boundRes', 'credit') === k ? ' selected' : ''}>${esc(k)}</option>`).join('')}</select></label><label class="field">下界 lo<input type="number" data-model="boundLo" value="${esc(value('boundLo', 0))}"></label><label class="field">上界 hi（不含）<input type="number" data-model="boundHi" value="${esc(value('boundHi', 1000))}"></label></div><div class="row" style="margin-top:8px"><button class="btn sm" data-act="set_bounds">提交范围</button><span class="muted small">示例 [0,1000)：0 与 999 合法，-1 与 1000 非法。库存或预计交易越界时整笔失败，不截断、不部分成交。</span></div></section>`;
  const t4write = `<section class="panel"><h2>T4 · 真实写入逐格 T1V</h2><p class="muted small" style="margin:7px 0">仅在 Host DEBUG 下可用。选择变量与坐标，写入一个合法值；越界不截断。写未知格也按声明默认值起算。${sel ? `上次选中的格是 (${sel[0]},${sel[1]})，下方快捷带入。` : '先在地图点一个格可带入坐标。'} 布尔填 true/false；整数填十进制；字符串按原文。</p><div class="formgrid three"><label class="field">变量定义<select data-model="t4var">${varDefs.map(x => `<option value="${esc(x.id)}"${selVar === x.id ? ' selected' : ''}>${esc(x.name)} · ${esc(x.kind || x.value_kind)} · [${esc(x.lo)},${esc(x.hi)})</option>`).join('')}</select></label><label class="field">x<input type="number" data-model="t4x" value="${esc(value('t4x', sel ? sel[0] : 3))}"></label><label class="field">y<input type="number" data-model="t4y" value="${esc(value('t4y', sel ? sel[1] : 4))}"></label><label class="field">要写入的值<input type="text" data-model="t4val" value="${esc(value('t4val', '1'))}"></label></div><div class="row" style="margin-top:8px"><button class="btn primary sm" data-act="t4_write">T4 写入这一格</button>${sel ? `<button class="btn sm ghost" data-act="t4_use_selected">带入当前选中 (${sel[0]},${sel[1]})</button>` : ''}<span class="muted small">要验证动态「木材」层实时变化，请在地图选用对应变量层，并观察同一格的图层数值。</span></div></section>`;
  const sourceForm = `<section class="panel"><h2>来源发行与自动调度</h2><div class="formgrid three"><label class="field">来源<select data-model="wakeSource">${sourceOpts}</select></label><label class="field">每次拟发行<input type="number" min="1" data-model="schedAmount" value="${esc(value('schedAmount', 2))}"></label><label class="field">周期 tick<input type="number" min="1" data-model="schedPeriod" value="${esc(value('schedPeriod', 10))}"></label></div><div class="row" style="margin-top:8px"><button class="btn teal sm" data-act="wake_source">立即发放一次</button><button class="btn sm" data-act="set_schedule">更新调度</button><span class="muted small">调度调整只影响后续到期；立即发放是额外、明示的试验发放，并进入账本。来源到期发放受库存上界约束。</span></div></section>`;
  const lifecycle = `<section class="panel"><h2>存档 · 重置 · 可复验证据</h2><p class="muted small" style="margin:7px 0">演练历史可归档保留；重置只归档完整旧档并创建新 world_id，旧身份页面会收到 409 而不能误写。导入只接受本机 archives 目录中已知的 JSON。</p><div class="row"><button class="btn sm" data-act="archive">立即归档当前</button><button class="btn sm danger" data-act="resetPrompt">重置演练…</button><button class="btn sm teal" data-act="export">导出当前证据 JSON</button><button class="btn sm" data-act="selftest">运行自检</button></div><div class="row" style="margin-top:9px"><label class="field grow">已有归档<select data-model="importName">${archives.map(n => `<option value="${esc(n)}"${value('importName') === n ? ' selected' : ''}>${esc(n)}</option>`).join('') || '<option value="">暂无归档</option>'}</select></label><button class="btn sm" data-act="import_archive"${archives.length ? '' : ' disabled'}>载入归档演练</button></div><p class="muted small" style="margin-top:7px">导出文件包含当前视图、世界只读快照与（仅 Host）脱敏诊断。不会包含模型 API key。归档、导出与测试用于把结果交给他人复核。</p></section>`;
  return top + `<div class="strategy-layout"><div>${viewPanel}${t4write}${variableForm}${resForm}${recipeForm}</div><div>${bounds}${sourceForm}${lifecycle}
    <section class="panel"><h2>Host 诊断快照</h2><div class="row" style="margin-top:6px"><button class="btn sm" data-act="download_debug">下载原始诊断 JSON</button><button class="btn sm ghost" data-act="refresh_diag">立即刷新</button></div><details><summary>展开当前 DEBUG 视图（结构与真值，用于复核）</summary><pre style="max-height:430px">${json(v)}</pre></details><details><summary>展开 admin_debug（Host 原始只读，不含 key）</summary><pre style="max-height:430px">${json(rawDiag)}</pre></details>
    <dl class="kv"><dt>已启用 DEBUG</dt><dd>${d.enabled ? '是' : '否'}</dd><dt>模型已加载</dt><dd>${S.model?.api_key_configured ? '凭据已配置' : '未配置（模拟可用）'}</dd><dt>最后内部错误</dt><dd class="mono small">${esc(S.diag?.last_internal_error || S.diag?.last_error || '—')}</dd></dl></section>
    </div></div>`;
}

/* ------------------------------- event wiring --------------------------- */
function bindInputs() {
  document.querySelectorAll('#main [data-model]').forEach(el => {
    const path = el.dataset.model;
    const set = () => {
      if (el.type === 'checkbox') setPath(path, el.checked);
      else if (el.multiple) setPath(path, Array.from(el.selectedOptions).map(o => o.value));
      else if (el.type === 'radio') { if (el.checked) setPath(path, el.value); }
      else setPath(path, el.value);
    };
    el.addEventListener(el.tagName === 'SELECT' || el.type === 'checkbox' || el.type === 'radio' ? 'change' : 'input', set);
  });
  const ls = $('#layerSel');
  if (ls) ls.addEventListener('change', () => { S.layer = ls.value; if (canAutoRender()) render(); });
  const tutorial = $('#main details.banner');
  if (tutorial) {
    // Update S synchronously on activation so an in-flight poll cannot render
    // the old open state in the small gap before the native toggle event.
    tutorial.querySelector('summary').addEventListener('click', e => {
      e.preventDefault();
      S.tutorialOpen = !tutorial.open;
      tutorial.open = S.tutorialOpen;
    });
    tutorial.addEventListener('toggle', () => { S.tutorialOpen = tutorial.open; });
  }
}
function readNumber(path, def, min = null) {
  const raw = value(path, def); const n = Number(raw);
  if (!Number.isFinite(n) || (min !== null && n < min)) throw new Error('请输入合法数值（' + (min !== null ? '至少 ' + min : '数字') + '）。');
  return n;
}
function parseScalar(raw) {
  const s = String(raw).trim();
  if (s === 'true') return true; if (s === 'false') return false;
  if (/^-?\d+$/.test(s)) return Number(s);
  return s;
}
function parseJsonField(path, label) {
  try { return JSON.parse(value(path, '')); } catch (e) { throw new Error(label + ' 不是合法 JSON：' + e.message); }
}

async function runAction(act, d) {
  if (S.busy) return;
  S.busy = true;
  try {
    let payload = null, special = false;
    switch (act) {
      case 'tick': payload = {action:'tick', count:Number(d.count || 1)}; break;
      case 'auto': { const r = await api('/api/auto', {method:'POST', body:{enabled:d.enabled === '1', interval:Number(S.view.server?.interval || 1)}}); return handleReceipt(r.data, '自动运行已切换'); }
      case 'step_unit': payload = {action:'step_unit', unit_id:d.id}; break;
      case 'step_t3': payload = {action:'step_t3', t3_id:d.id}; break;
      case 'fund_unit': payload = {action:'fund_unit', unit_id:d.id, amount:readNumber('fund.' + d.id, 5, 1)}; break;
      case 'transfer_ground': payload = {action:'transfer_ground', unit_id:d.id, resource:value('pick.' + d.id + '.resource', 'credit'), amount:readNumber('pick.' + d.id + '.amount', 1, 1), direction:value('pick.' + d.id + '.dir', 'pickup')}; break;
      case 'handoff': payload = {action:'handoff', unit_id:d.id, tower_id:value('supply.' + d.id + '.target', ''), amount:readNumber('supply.' + d.id + '.amount', 1, 1)}; break;
      case 'vault_deposit': payload = {action:'vault_deposit', unit_id:d.id, vault_id:value('supply.' + d.id + '.target', ''), amount:readNumber('supply.' + d.id + '.amount', 1, 1)}; break;
      case 'vault_withdraw': payload = {action:'vault_withdraw', unit_id:d.id, vault_id:value('supply.' + d.id + '.target', ''), amount:readNumber('supply.' + d.id + '.amount', 1, 1)}; break;
      case 'break': payload = {action:'break', unit_id:d.id, x:readNumber('break.' + d.id + '.x', 0), y:readNumber('break.' + d.id + '.y', 0)}; break;
      case 'fund_defense': payload = {action:'fund_defense', t3_id:d.id, amount:readNumber('defense.' + d.id + '.amount', 5, 1)}; break;
      case 'set_defense': payload = {action:'set_defense', t3_id:d.id, enabled:d.enabled === '1', intercept:checked('defense.' + d.id + '.intercept', true)}; break;
      case 'inventory_policy': payload = {action:'inventory_policy', t3_id:d.id, mode:value('policy.' + d.id, 'open')}; break;
      case 'whitelist_add': case 'whitelist_remove': payload = {action:act, t3_id:d.id, target:value('wl.' + d.id + '.target', ''), entry_action:value('wl.' + d.id + '.action', 'deliver'), entry:value('wl.' + d.id + '.entry', d.id)}; break;
      case 'produce': {
        const card = value('prod.card.' + d.id, '');
        const [card_id, version] = card ? card.split('@') : ['', ''];
        payload = {action:'produce', t3_id:d.id, kind:value('prod.kind', 'collector'), x:readNumber('prod.x.' + d.id, 0), y:readNumber('prod.y.' + d.id, 0), card_id:card_id, card_version:version || null, start_credit:readNumber('prod.start.' + d.id, 8, 0)};
        delete payload.card_id; if (card_id) payload.card_id = card_id;
        break;
      }
      case 'load_card': {
        const cid = d.id, ver = Number(d.version || 1); let target = '';
        const s = S.selected;
        if (s?.kind === 'unit' && S.view.units[s.id]?.owner === S.session.player) target = s.id;
        else if (s?.kind === 't3' && S.view.t3s[s.id]?.owner === S.session.player) target = s.id;
        if (!target) { const card = S.view.cards.find(c => c.id === cid); if (card?.scope === 'T3') target = Object.values(S.view.t3s || {}).find(t => t.owner === S.session.player)?.id || ''; else if (card?.scope === 'T2') target = Object.values(S.view.units || {}).find(u => u.owner === S.session.player)?.id || ''; }
        if (!target) throw new Error('没有可装载该卡的自己的实体。');
        payload = {action:'load', entity_id:target, card_id:cid, version:ver, replace:true}; break;
      }
      case 'parse_goal': { const r = await api('/api/action', {method:'POST', body:{action:'parse_goal', goal:value('goal', '')}}); if (!r.data.ok) { S.plan = null; return handleReceipt(r.data); } S.plan = r.data.result; S.generated = null; toast('解析成功：尚未生成、未装载、未扣费。'); return; }
      case 'generate': {
        const mode = value('mode', 'sim');
        if (mode === 'real' && !checked('authorize', false)) throw new Error('调用真实模型前请勾选明确授权。');
        payload = {action:'generate', goal:value('goal', ''), mode, authorize_real:checked('authorize', false), entity_id:value('llmEntity', 'u.1')}; break;
      }
      case 'model_config': case 'model_test': case 'model_refresh': {
        if (act === 'model_refresh') { await refreshModel(); toast('模型状态已刷新'); return; }
        if (act === 'model_test') { const r = await api('/api/model/test', {method:'POST', body:{}}); await refreshModel(); if (r.data.endpoint_reachable) { toast(r.data.model_listed ? '端点可达，配置模型在列；尚未验证真实生成' : '端点可达，但配置模型未出现在列表中'); return; } return handleReceipt(r.data); }
        const body = {endpoint:value('m_endpoint', ''), model:value('m_model', ''), timeout:readNumber('m_timeout', 30, 1)};
        if (value('m_key', '')) body.api_key = value('m_key', ''); F.m_key = ''; F.m_timeout = undefined;
        const r = await api('/api/model/config', {method:'POST', body}); if (r.data.ok) { await refreshModel(); return handleReceipt(r.data, '模型连接已保存到本次 Host 运行内存'); } return handleReceipt(r.data);
      }
      case 'compose': {
        const ids = Array.isArray(F.composeIds) ? F.composeIds : [];
        if (!ids.length) throw new Error('至少选择一段卡牌片段。');
        payload = {action:'compose', name:value('composeName', ''), card_ids:ids}; break;
      }
      case 'patch': payload = {action:'patch', card_id:value('patchCard', ''), base_version:readNumber('patchBase', 1, 1), changes:parseJsonField('patchChanges', '变更内容')}; break;
      case 'restore_card': payload = {action:'restore_card', card_id:d.id, version:Number(d.version)}; break;
      case 'manufacture': case 'recycle': payload = {action:act, recipe_id:d.id, t3_id:Object.values(S.view.t3s || {}).find(t => t.owner === S.session.player)?.id || '', count:readNumber('recipe.' + d.id, 1, 1)}; break;
      case 'preview_recipe': { const rcp = S.view.recipes[d.id]; if (!rcp) throw new Error('没有此配方。'); const r = await api('/api/action', {method:'POST', body:{action:'preview_recipe', inputs:rcp.inputs, outputs:rcp.outputs, extra_loss:rcp.extra_loss || '0', fee:rcp.fee}}); if (r.data.ok) { S.lastResult = r.data.result; openModal(`<h2>配方试算 · ${esc(rcp.name)}</h2><p class="muted small">理论值、取整界限、额外损耗与最终结算由引擎统一计算；试算不改库存。</p><pre>${json(r.data.result)}</pre><div class="row end"><button class="btn primary" data-act="close_modal">知道了</button></div>`); } else toast(r.data.error || '试算失败', true); return; }
      case 'register_variable': {
        const kind = value('rv_kind', 'int'); let def = value('rv_default', '0');
        if (kind === 'int') def = Number(def); else if (kind === 'bool') def = String(def).trim() === 'true' || def === true; else def = String(def);
        payload = {action:'register_variable', name:value('rv_name', ''), value_kind:kind, default:def, lo:readNumber('rv_lo', 0), hi:readNumber('rv_hi', 100), description:value('rv_desc', ''), writable_by:value('rv_writable', 'local_t1')}; break;
      }
      case 'register_resource': payload = {action:'register_resource', name:value('rr_name', ''), display:value('rr_display', ''), unit_value:value('rr_value', '1'), usage:value('rr_usage', ''), lo:readNumber('rr_lo', 0), hi:readNumber('rr_hi', 100000)}; break;
      case 'register_recipe': payload = {action:'register_recipe', recipe_id:value('rc_id', ''), name:value('rc_name', ''), inputs:parseJsonField('rc_inputs', '投入'), outputs:parseJsonField('rc_outputs', '产出'), extra_loss:value('rc_loss', '0'), fee:readNumber('rc_fee', 1, 0), description:value('rc_desc', ''), recovery:checked('rc_recovery')}; break;
      case 'set_bounds': payload = {action:'set_bounds', name:value('boundRes', 'credit'), lo:readNumber('boundLo', 0), hi:readNumber('boundHi', 1000)}; break;
      case 't4_write': payload = {action:'t4_set_variable', var_id:value('t4var', ''), x:readNumber('t4x', 0), y:readNumber('t4y', 0), value:parseScalar(value('t4val', '0'))}; break;
      case 't4_use_selected': if (S.selected?.kind === 'cell') { F.t4x = S.selected.x; F.t4y = S.selected.y; render(); } return;
      case 'register_recipe_placeholder': return;
      case 'wake_source': payload = {action:'wake_source', source_id:value('wakeSource', d.id || 'source.alpha')}; break;
      case 'set_schedule': payload = {action:'set_schedule', source_id:value('wakeSource', 'source.alpha'), issue_amount:readNumber('schedAmount', 2, 1), period:readNumber('schedPeriod', 10, 1)}; break;
      case 'debug_apply': {
        S.debug = {enabled:checked('dbgEnabled', false), full_vision:checked('dbgVision', false), full_intel:checked('dbgIntel', false), hide_tick:checked('dbgHide', false), observer:value('dbgObserver', S.session.player)};
        S.selected = null; S.layer = '__overview'; await refreshDiag(); await refresh(true); toast(S.debug.enabled ? 'DEBUG 视角已应用' : '已回到普通视图'); return;
      }
      case 'refresh_diag': await refreshDiag(); render(); toast('Host 诊断已刷新'); return;
      case 'download_debug': {
        const blob = new Blob([JSON.stringify(S.diag || S.view, null, 2)], {type:'application/json;charset=utf-8'});
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'ordiva-debug-' + S.view.world_id + '-t' + S.view.tick + '.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 3000); return;
      }
      case 'close_modal': closeModal(); return;
      case 'archive': { const r = await api('/api/archive', {method:'POST', body:{}}); await refreshDiag(); return handleReceipt(r.data, '当前演练已归档'); }
      case 'resetPrompt': openModal(`<h2>重置演练？</h2><p>当前世界会先写入本机归档，然后用新的 world_id 建立所选场景。旧页面将因 409 停止写入，玩家需重新进入邀请链接。</p><div class="row end"><button class="btn ghost" data-act="close_modal">取消</button>${[['tutorial','重建教程演练'],['blank','空白练习'],['formal','正式双人对局']].map(([m,l]) => `<button class="btn ${m === 'blank' ? 'primary' : ''}" data-act="reset_mode" data-mode="${m}">${l}</button>`).join('')}</div>`); return;
      case 'reset_mode': { const r = await api('/api/reset', {method:'POST', body:{mode:d.mode}}); if (!r.data.ok) return handleReceipt(r.data); closeModal(); adoptSession({token:r.data.session_token, player:'owner', name:S.session?.name || 'Host', admin:true, world_id:r.data.world_id, world_epoch:r.data.world_epoch, join_url:r.data.join_url}); await reenter(); toast('已归档旧档并建立新世界：' + modeName(d.mode)); return; }
      case 'import_archive': {
        const name = value('importName', S.archives[0]?.name || S.archives[0]?.filename || S.archives[0] || '');
        if (!name) throw new Error('尚无归档可导入。'); if (!confirm('载入归档会先归档当前世界，然后替换为所选存档。继续吗？')) return;
        const r = await api('/api/import_archive', {method:'POST', body:{name}}); if (!r.data.ok) return handleReceipt(r.data); adoptSession({token:r.data.session_token, player:'owner', name:S.session?.name || 'Host', admin:true, world_id:r.data.world_id, world_epoch:r.data.world_epoch, join_url:r.data.join_url}); await reenter(); toast('归档已载入为当前演练。'); return;
      }
      case 'export': {
        const r = await fetch('/api/export?world_id=' + encodeURIComponent(S.session.world_id), {headers:S.session.token ? {'x-ordiva-token':S.session.token} : {}});
        if (!r.ok) { let b = {}; try { b = await r.json(); } catch (_) {} return handleReceipt({ok:false, code:'export', error:b.error || ('导出失败 HTTP ' + r.status)}); }
        const blob = await r.blob(); const cd = r.headers.get('content-disposition') || ''; const m = cd.match(/filename="?([^";]+)/i);
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = m ? m[1] : ('ordiva-evidence-' + S.session.world_id + '-t' + S.view.tick + '.json'); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 3000); toast('证据导出已下载（不包含模型 API key）。'); return;
      }
      case 'selftest': { const r = await api('/api/selftest', {method:'POST', body:{}}); openModal(`<h2>Ordiva 自检</h2><pre>${json(r.data)}</pre><div class="row end"><button class="btn primary" data-act="close_modal">关闭</button></div>`); return; }
      default: toast('此操作暂未接入界面。', true); return;
    }
    if (!payload) return;
    const r = await api('/api/action', {method:'POST', headers:{'content-type':'application/json'}, body:payload});
    handleReceipt(r.data, null, act);
  } catch (e) { toast(e.message || String(e), true); }
  finally { S.busy = false; if (!S.ended) await refresh(true); }
}
function handleReceipt(receipt, success = null, act = '') {
  if (!receipt || !receipt.ok) {
    toast((receipt?.error || '操作失败') + (receipt?.code ? '  [' + receipt.code + ']' : ''), true);
    return;
  }
  if (act === 'generate') { S.generated = receipt.result; S.plan = null; toast('生成与装载成功，查看下方费用明细。'); return; }
  if (act === 'load_card') { toast('卡牌已装载，本 tick 不会立刻运行。'); return; }
  if (act === 'parse_goal') toast('解析成功。'); 
  if (receipt.replayed) toast('该请求此前已结算；这是原回执，没有重复扣费。');
  else toast(success || '操作成功，已写入权威世界。');
  return;
}
async function reenter() {
  S.ended = false; S.selected = null; S.plan = null; S.generated = null; S.layer = '__overview';
  S.tutorialOpen = true;
  for (const k of Object.keys(F)) delete F[k];
  const r = await api('/api/bootstrap' + (S.session?.token ? '?token=' + encodeURIComponent(S.session.token) : ''));
  if (!r.data.ok) { showLanding(r.data, ''); return; }
  adoptSession(r.data); F.dbgObserver = S.session.player; await refresh(true);
}

document.addEventListener('click', async e => {
  const modal = e.target.closest('#modal [data-act]');
  if (modal) { e.preventDefault(); await runAction(modal.dataset.act, {...modal.dataset}); return; }
  const tab = e.target.closest('[data-tab]');
  if (tab) { S.tab = tab.dataset.tab; if (S.tab === 'cards' && S.admin) { refreshModel().then(() => { if (canAutoRender()) render(); }); refreshDiag().then(() => { if (canAutoRender()) render(); }); } render(); return; }
  const stab = e.target.closest('[data-stab]');
  if (stab) { S.strategyTab = stab.dataset.stab; if (S.admin) refreshDiag().then(() => { if (canAutoRender()) render(); }); render(); return; }
  const sel = e.target.closest('#main [data-select]');
  if (sel) { const p = sel.dataset.select.split(':'); S.selected = p[0] === 'cell' ? {kind:'cell',x:Number(p[1]),y:Number(p[2])} : {kind:p[0], id:p.slice(1).join(':')}; render(); return; }
  const cell = e.target.closest('#main [data-cell]');
  if (cell) { const [x,y] = cell.dataset.cell.split(',').map(Number); S.selected = {kind:'cell',x,y}; render(); return; }
  // The status bar (tick controls and auto-run) is rendered outside #main.
  const btn = e.target.closest('#main [data-act], #statusbar [data-act]');
  if (btn) { e.preventDefault(); if (btn.disabled) return; await runAction(btn.dataset.act, {...btn.dataset}); return; }
});
document.addEventListener('submit', e => e.preventDefault());
init();
