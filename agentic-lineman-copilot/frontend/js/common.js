// Shared helpers for every page: API client, header/nav, polling, toasts, badges, charts.
// Plain ES module, no build step. Pages import what they need from here.

export const POLL_MS = 3000

// ------------------------------------------------------------------ API
// Same origin by default (FastAPI serves this site). Set window.API_BASE to point elsewhere.
// If the page is opened from another local server (e.g. VS Code Live Server on :5500),
// talk to the backend on localhost:8000 instead.
const LOCAL = ['localhost', '127.0.0.1'].includes(location.hostname)
const API_BASE = window.API_BASE || (LOCAL && location.port && location.port !== '8000' ? `http://${location.hostname}:8000` : '')
const PIN_KEY = 'reviewer_pin'
export const getPin = () => sessionStorage.getItem(PIN_KEY)
export const setPin = (pin) => (pin ? sessionStorage.setItem(PIN_KEY, pin) : sessionStorage.removeItem(PIN_KEY))

async function request(path, { method = 'GET', body, form } = {}) {
  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (getPin()) headers['X-Reviewer-PIN'] = getPin()
  const res = await fetch(API_BASE + path, { method, headers, body: form || (body ? JSON.stringify(body) : undefined) })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${res.status})`)
    err.status = res.status
    throw err
  }
  return data
}

export const api = {
  transformers: () => request('/api/transformers'),
  transformer: (id) => request(`/api/transformers/${encodeURIComponent(id)}`),
  history: (id) => request(`/api/transformers/${encodeURIComponent(id)}/history`),
  injectFault: (id, fault) => request(`/api/transformers/${encodeURIComponent(id)}/inject-fault`, { method: 'POST', body: { fault } }),
  reset: (id) => request(`/api/transformers/${encodeURIComponent(id)}/reset`, { method: 'POST' }),
  tickets: (status) => request(`/api/tickets${status ? `?status=${status}` : ''}`),
  ticket: (id) => request(`/api/tickets/${id}`),
  review: (id, decision, note) => request(`/api/tickets/${id}/review`, { method: 'POST', body: { decision, note } }),
  simulatePhoto: (id, file) => {
    const form = new FormData()
    form.append('file', file)
    return request(`/api/tickets/${id}/simulate-photo`, { method: 'POST', form })
  },
  linemen: () => request('/api/linemen'),
  agentLog: (limit = 100) => request(`/api/agent-log?limit=${limit}`),
  queue: () => request('/api/queue'),
  stats: () => request('/api/stats'),
  verifyPin: (pin) => request('/api/auth/verify', { method: 'POST', body: { pin } }),
}

export const photoUrl = (u) => (!u ? null : u.startsWith('http') ? u : API_BASE + u)

// ------------------------------------------------------------------ utils
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
/** Escape text before putting it in innerHTML (names, notes and captions come from users). */
export const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ESC[c])
export const $ = (sel, root = document) => root.querySelector(sel)
export const fmtTime = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'short', timeStyle: 'medium' }) : '–')
export const fmtClock = (iso) => (iso ? new Date(iso).toLocaleTimeString() : '')
export const fix = (n, d = 1) => (n == null ? '–' : Number(n).toFixed(d))

/** Call fn now and every ms. fn receives nothing; errors are passed to onError. Returns a stop function. */
export function poll(fn, ms = POLL_MS, onError = console.warn) {
  let stopped = false
  const tick = async () => {
    try { await fn() } catch (e) { onError(e) }
    if (!stopped) timer = setTimeout(tick, ms)
  }
  let timer = setTimeout(tick, 0)
  return () => { stopped = true; clearTimeout(timer) }
}

// ------------------------------------------------------------------ UI pieces
const BADGE = {
  Healthy: 'b-green', Watch: 'b-amber', Critical: 'b-red',
  assigned: 'b-slate', awaiting_photo: 'b-sky', pending_review: 'b-amber', retake: 'b-orange',
  escalated: 'b-pink', closed: 'b-green', P1: 'b-red', P2: 'b-amber', P3: 'b-sky',
}
const LABEL = { awaiting_photo: 'Awaiting photo', pending_review: 'Pending review' }
export function badge(v) {
  if (!v) return ''
  const label = LABEL[v] || v.charAt(0).toUpperCase() + v.slice(1)
  return `<span class="badge ${BADGE[v] || 'b-slate'}">${esc(label)}</span>`
}

export const riskColor = (r) => (r >= 70 ? '#ef4444' : r >= 40 ? '#fbbf24' : '#34d399')

export function riskBar(v) {
  return `<span class="riskbar"><span class="track"><span class="fill" style="display:block;width:${Math.min(100, v)}%;background:${riskColor(v)}"></span></span>
    <span class="val" style="color:${riskColor(v)}">${v.toFixed(0)}%</span></span>`
}

/** Semi-circular gauge (SVG string). */
export function meter(value, label) {
  const v = Math.min(100, Math.max(0, value))
  const rad = (Math.PI * (180 - (v / 100) * 180)) / 180
  const x = (100 + 80 * Math.cos(rad)).toFixed(1)
  const y = (100 - 80 * Math.sin(rad)).toFixed(1)
  const arc = v > 0.5 ? `<path d="M20 100 A80 80 0 0 1 ${x} ${y}" stroke="${riskColor(v)}" stroke-width="14" fill="none" stroke-linecap="round"/>` : ''
  return `<svg class="meter" viewBox="0 0 200 120">
    <path d="M20 100 A80 80 0 0 1 180 100" stroke="#1e3a5f" stroke-width="14" fill="none" stroke-linecap="round"/>${arc}
    <text x="100" y="92" text-anchor="middle" font-size="30" font-weight="600" fill="${riskColor(v)}">${v.toFixed(0)}%</text>
    <text x="100" y="114" text-anchor="middle" font-size="10" fill="#94a3b8">${esc(label)}</text></svg>`
}

/** Area sparkline (SVG string) with an optional dashed warning line. */
export function sparkline(values, { warn = null, color = '#22d3ee', id = 's' } = {}) {
  const W = 300, H = 72, P = 4
  if (!values.length) return `<svg viewBox="0 0 ${W} ${H}"></svg>`
  let lo = Math.min(...values), hi = Math.max(...values)
  if (warn != null) { lo = Math.min(lo, warn); hi = Math.max(hi, warn) }
  if (hi - lo < 1e-6) { hi += 1; lo -= 1 }
  const pad = (hi - lo) * 0.1
  lo -= pad; hi += pad
  const X = (i) => (values.length === 1 ? W : (i / (values.length - 1)) * W)
  const Y = (v) => P + (H - 2 * P) * (1 - (v - lo) / (hi - lo))
  const pts = values.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`)
  const line = `M${pts.join(' L')}`
  const area = `${line} L${W},${H} L0,${H} Z`
  const warnLine = warn != null ? `<line x1="0" x2="${W}" y1="${Y(warn).toFixed(1)}" y2="${Y(warn).toFixed(1)}" stroke="#fbbf24" stroke-dasharray="4 4" stroke-opacity=".6"/>` : ''
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="g-${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".4"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
    <path d="${area}" fill="url(#g-${id})"/>${warnLine}
    <path d="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`
}

// ------------------------------------------------------------------ toasts & lightbox
export function toast(text, tone = 'info') {
  let box = $('.toasts')
  if (!box) { box = Object.assign(document.createElement('div'), { className: 'toasts' }); document.body.append(box) }
  const el = Object.assign(document.createElement('div'), { className: `toast ${tone}`, textContent: text })
  box.append(el)
  setTimeout(() => el.remove(), 5000)
}

export function lightbox(src) {
  const el = document.createElement('div')
  el.className = 'lightbox'
  el.innerHTML = `<img src="${esc(src)}" alt="Repair photo (zoomed)">`
  el.onclick = () => el.remove()
  document.body.append(el)
}

/** Hidden file input + button that uploads a photo as if the lineman sent it on Telegram. */
export function simulatePhotoButton(ticketId, onDone) {
  const wrap = document.createElement('span')
  wrap.innerHTML = `<input type="file" accept="image/jpeg,image/png,image/webp" hidden><button class="btn btn-ghost">📤 Simulate photo</button>`
  const [input, btn] = wrap.children
  btn.onclick = () => {
    if (!getPin()) return toast('Log in on the Review queue page first (reviewer PIN).', 'warn')
    input.click()
  }
  input.onchange = async () => {
    const file = input.files[0]
    input.value = ''
    if (!file) return
    btn.disabled = true
    btn.textContent = 'Uploading…'
    try {
      await api.simulatePhoto(ticketId, file)
      toast('Photo uploaded as if sent from Telegram', 'ok')
      onDone?.()
    } catch (e) {
      toast(e.message, 'error')
    } finally {
      btn.disabled = false
      btn.textContent = '📤 Simulate photo'
    }
  }
  return wrap
}

// ------------------------------------------------------------------ header / nav
const NAV = [
  ['index.html', 'Dashboard'], ['pipeline.html', 'Agent pipeline'], ['review.html', 'Review queue'],
  ['tickets.html', 'Tickets'], ['linemen.html', 'Linemen'], ['architecture.html', 'Architecture'], ['about.html', 'About'],
]
export let latestStats = null
const statsListeners = []
export const onStats = (fn) => statsListeners.push(fn)

/** Render the shared header and start the global pollers (status bar + new-photo toasts). */
export function initShell(active) {
  const header = document.createElement('header')
  header.className = 'topbar'
  header.innerHTML = `
    <div class="topbar-inner">
      <a class="brand" href="index.html"><span class="brand-icon">⚡</span>
        <span><div class="brand-title">Agentic Lineman Copilot</div><div class="brand-sub">TX-ELE-01 · Odisha DISCOM control room</div></span></a>
      <button class="btn btn-ghost menu-btn" aria-label="Menu">☰</button>
      <nav class="nav">${NAV.map(([href, label]) =>
        `<a href="${href}" class="${href === active ? 'active' : ''}">${label}${href === 'review.html' ? '<span class="count hidden" id="pending-count"></span>' : ''}</a>`).join('')}</nav>
    </div>
    <div class="statusbar"><div class="statusbar-inner" id="statusbar"><span class="dim">Connecting…</span></div></div>`
  document.body.prepend(header)
  $('.menu-btn', header).onclick = () => $('.nav', header).classList.toggle('open')

  poll(async () => {
    latestStats = await api.stats()
    renderStatus(latestStats)
    statsListeners.forEach((fn) => fn(latestStats))
  }, POLL_MS, () => { $('#statusbar').innerHTML = '<span class="red">● Backend unreachable</span>' })

  // Toast whenever a new photo lands in the review queue, on any page.
  let seen = null
  poll(async () => {
    const list = await api.tickets('pending_review')
    const ids = new Set(list.map((t) => t.id))
    if (seen) list.filter((t) => !seen.has(t.id)).forEach((t) =>
      toast(`📷 New photo received: ${t.wo_number} (${t.transformer_id}, ${t.lineman?.name || 'lineman'})`))
    seen = ids
    const c = $('#pending-count')
    c.textContent = list.length
    c.classList.toggle('hidden', list.length === 0)
  })
}

function renderStatus(s) {
  const tg = s.telegram
  const tgHtml = tg.enabled
    ? `<span class="${tg.running && !tg.last_error ? 'green' : 'amber'}">● Telegram ${tg.bot_username ? '@' + esc(tg.bot_username) : ''} ${tg.running ? 'polling' : 'starting'}${tg.last_error ? ' (' + esc(tg.last_error) + ')' : ''}</span>`
    : '<span class="amber">● Telegram disabled (no TELEGRAM_BOT_TOKEN) — use "Simulate photo"</span>'
  $('#statusbar').innerHTML = `<span class="green">● Backend live</span>${tgHtml}
    <span>DB: ${esc(s.storage.database)} · Photos: ${esc(s.storage.photos)}</span><span>Linemen linked: ${s.linemen_linked}/3</span>`
}
