// Shared helpers for every page: API client, header/nav, polling, toasts, badges, charts.
// Plain ES module, no build step. Pages import what they need from here.

export const POLL_MS = 3000

// ------------------------------------------------------------------ API
// Same origin by default (FastAPI serves this site). Set window.API_BASE to point elsewhere.
// If the page is opened from another local server (e.g. VS Code Live Server on :5500),
// talk to the backend on localhost:8000 instead.
const LOCAL = ['localhost', '127.0.0.1'].includes(location.hostname)
const STATIC_DEV_PORTS = ['5500', '5501', '5173', '3000', '8080'] // Live Server, Vite, etc. (no backend there)
const API_BASE = window.API_BASE || (LOCAL && STATIC_DEV_PORTS.includes(location.port) ? `http://${location.hostname}:8000` : '')

async function request(path, { method = 'GET', body, form } = {}) {
  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  const res = await fetch(API_BASE + path, { method, headers, body: form || (body ? JSON.stringify(body) : undefined) })
  // The whole site needs an admin login (checked by the server). Signed out or session expired -> login page.
  if (res.status === 401 || res.status === 403) { location.replace('/admin-login.html'); throw new Error('Please sign in') }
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
  unlinkLineman: (id) => request(`/api/linemen/${id}/unlink`, { method: 'POST' }),
  reassignLineman: (id, to) => request(`/api/linemen/${id}/reassign`, { method: 'POST', body: { to_lineman_id: to } }),
  agentLog: (limit = 100) => request(`/api/agent-log?limit=${limit}`),
  queue: () => request('/api/queue'),
  stats: () => request('/api/stats'),
  weather: () => request('/api/weather'),
  weatherCheck: () => request('/api/weather/check', { method: 'POST' }),
  weatherTest: (on) => request('/api/weather/test', { method: 'POST', body: { on } }),
}

// ------------------------------------------------------------------ weather alerts
const WX_ICON = { cyclone: '🌀', storm: '⛈️', heavy_rain: '🌧️', wind: '💨' }
const WX_TONE = { severe: 'red', warning: 'amber', advisory: 'sky' }
const wxTime = (t) => (t ? new Date(t).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : 'next 48 h')

const skyIcon = (p) => {
  const c = (p.condition || '').toLowerCase()
  if (c.includes('thunder')) return '⛈️'
  if (c.includes('heavy') || c.includes('violent')) return '🌧️'
  if (c.includes('rain') || c.includes('drizzle') || c.includes('shower')) return '🌦️'
  if (c.includes('fog')) return '🌫️'
  if (c.includes('overcast') || c === 'cloudy') return '☁️'
  if (c.includes('partly')) return p.day ? '⛅' : '☁️'
  return p.day ? '☀️' : '🌙'
}
const n0 = (v) => (v == null ? '–' : Math.round(v))

/** HTML for the current weather across Khordha district + the 48 h outlook. */
export function districtWeather(w) {
  const d = w.district
  if (!d || !d.places || !d.places.length) return '<div class="tiny dim">Loading district weather…</div>'
  return `<div class="wx-district">${d.places.map((p) => `
    <div class="wx-place">
      <div class="tiny muted">${esc(p.name)}</div>
      <div class="wx-temp"><span>${skyIcon(p)}</span> ${n0(p.temp)}°C</div>
      <div class="small">${esc(p.condition)}</div>
      <div class="tiny dim">${p.feels != null ? `Feels ${n0(p.feels)}° · ` : ''}Humidity ${n0(p.humidity)}%</div>
      <div class="tiny dim">Wind ${n0(p.wind)} km/h · gusts ${n0(p.gust)}${p.rain ? ` · rain ${p.rain} mm` : ''}</div>
    </div>`).join('')}</div>`
}

/** HTML for the live weather alerts (all of them, or only those affecting txId). */
export function weatherBanner(w, txId = null) {
  const alerts = (w.alerts || []).filter((a) => !txId || a.transformers.some((t) => t.id === txId))
  const checked = w.checked_at ? `checked ${new Date(w.checked_at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}` : 'checking…'
  const src = 'Khordha district live weather'
  if (!alerts.length) return ''   // calm weather: show nothing, the box appears only when a warning is due
  return alerts.map((a) => {
    const sent = a.notified.filter((n) => n.sent).map((n) => esc(n.name))
    const unlinked = a.notified.filter((n) => !n.linked).map((n) => esc(n.name))
    const who = a.severity === 'advisory' ? 'Advisory only, no message sent.'
      : [sent.length ? `Warning sent to ${sent.join(', ')} on Telegram.` : '', unlinked.length ? `<span class="amber">Not on Telegram: ${unlinked.join(', ')}</span>` : ''].filter(Boolean).join(' ')
    const places = txId ? '' : ` · ${a.transformers.length} transformer${a.transformers.length > 1 ? 's' : ''}: ${a.transformers.slice(0, 8).map((t) => esc(t.village)).join(', ')}${a.transformers.length > 8 ? '…' : ''}`
    return `<div class="wx wx-${WX_TONE[a.severity]}"><span class="wx-icon">${WX_ICON[a.hazard] || '⚠️'}</span><div>
      <b>${a.test ? '[TEST] ' : ''}${esc(a.title)} expected around ${esc(wxTime(a.peak_time))}</b>
      <span class="badge b-${WX_TONE[a.severity]}">${esc(a.severity)}</span>
      <div class="small">Gusts up to ${Math.round(a.max_gust)} km/h · rain up to ${Math.round(a.rain_24h)} mm in 24 h${places}</div>
      <div class="small muted">${esc(a.advice)}</div>
      <div class="tiny dim">${who} · ${src} · ${checked}</div></div></div>`
  }).join('')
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

// Colours are CSS variables, so they follow the dark / light theme automatically.
export const riskColor = (r) => (r >= 70 ? 'var(--red)' : r >= 40 ? 'var(--amber)' : 'var(--green)')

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
  const arc = v > 0.5 ? `<path d="M20 100 A80 80 0 0 1 ${x} ${y}" style="stroke:${riskColor(v)}" stroke-width="14" fill="none" stroke-linecap="round"/>` : ''
  return `<svg class="meter" viewBox="0 0 200 120">
    <path d="M20 100 A80 80 0 0 1 180 100" style="stroke:var(--surface-3)" stroke-width="14" fill="none" stroke-linecap="round"/>${arc}
    <text x="100" y="92" text-anchor="middle" font-size="30" font-weight="700" style="fill:${riskColor(v)}">${v.toFixed(0)}%</text>
    <text x="100" y="114" text-anchor="middle" font-size="10" style="fill:var(--muted)">${esc(label)}</text></svg>`
}

/** Area sparkline (SVG string) with an optional dashed warning line. */
export function sparkline(values, { warn = null, color = 'var(--accent)', id = 's' } = {}) {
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
  const warnLine = warn != null ? `<line x1="0" x2="${W}" y1="${Y(warn).toFixed(1)}" y2="${Y(warn).toFixed(1)}" style="stroke:var(--amber)" stroke-dasharray="4 4" stroke-opacity=".7" vector-effect="non-scaling-stroke"/>` : ''
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="g-${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:${color};stop-opacity:.35"/><stop offset="1" style="stop-color:${color};stop-opacity:0"/></linearGradient></defs>
    <path d="${area}" fill="url(#g-${id})"/>${warnLine}
    <path d="${line}" fill="none" style="stroke:${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`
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
  wrap.innerHTML = `<input type="file" accept="image/jpeg,image/png,image/webp" hidden><button class="btn btn-ghost">Upload photo</button>`
  const [input, btn] = wrap.children
  btn.onclick = () => {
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
      btn.textContent = 'Upload photo'
    }
  }
  return wrap
}

// ------------------------------------------------------------------ theme
// The page's <head> sets data-theme before first paint (no flash); this keeps it in sync.
const THEME_KEY = 'theme'
export const getTheme = () => document.documentElement.dataset.theme || 'dark'
export function setTheme(theme) {
  document.documentElement.dataset.theme = theme
  try { localStorage.setItem(THEME_KEY, theme) } catch { /* private mode */ }
  document.querySelectorAll('.theme-toggle [data-theme-set]').forEach((b) =>
    b.setAttribute('aria-pressed', String(b.dataset.themeSet === theme)))
}

// ------------------------------------------------------------------ header / nav
const ICON = {
  overview: '<path d="M3 13h8V3H3zM13 21h8V11h-8zM3 21h8v-6H3zM13 3v6h8V3z"/>',
  orders: '<path d="M9 5h10M9 12h10M9 19h10"/><circle cx="4.5" cy="5" r="1.5"/><circle cx="4.5" cy="12" r="1.5"/><circle cx="4.5" cy="19" r="1.5"/>',
  review: '<path d="M4 7h3l2-3h6l2 3h3v12H4z"/><circle cx="12" cy="13" r="3.5"/>',
  tickets: '<path d="M4 6h16v4a2 2 0 0 0 0 4v4H4v-4a2 2 0 0 0 0-4z"/><path d="M14 6v12" stroke-dasharray="2 2"/>',
  team: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.2A5 5 0 0 1 21.5 19"/>',
  system: '<rect x="3" y="3" width="18" height="6" rx="1.5"/><rect x="3" y="15" width="18" height="6" rx="1.5"/><path d="M12 9v6"/>',
  about: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
}
export const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[name]}</svg>`

const NAV = [
  ['', [['index.html', 'About the project', 'about']]],
  ['Functions', [['dashboard.html', 'Dashboard', 'overview'], ['pipeline.html', 'Work orders', 'orders'], ['review.html', 'Photo review', 'review'], ['tickets.html', 'Tickets', 'tickets']]],
  ['Team', [['linemen.html', 'Field team', 'team']]],
  ['Admin', [['admin/dashboard', 'Admin console', 'system']]],
]
const TITLES = Object.fromEntries(NAV.flatMap(([, items]) => items.map(([href, label]) => [href, label])))
export let latestStats = null
const statsListeners = []
export const onStats = (fn) => statsListeners.push(fn)

/** Build the sidebar + top bar around the page's <main>, and start the global pollers (status + new-photo toasts). */
export function initShell(active, title) {
  const main = document.querySelector('main')
  const app = Object.assign(document.createElement('div'), { className: 'app' })
  app.innerHTML = `
    <aside class="sidebar" id="sidebar">
      <a class="brand" href="index.html"><img class="brand-icon" src="img/logo.svg" alt="" width="40" height="40">
        <span><div class="brand-title">Bidyut Rakshak</div><div class="brand-sub">Predict. Prevent. Power on.</div></span></a>
      <nav class="nav" aria-label="Main">${NAV.map(([group, items]) => `${group ? `<div class="nav-label">${group}</div>` : ''}${items.map(([href, label, ic]) =>
        `<a href="${href}" class="${href === active ? 'active' : ''}" ${href === active ? 'aria-current="page"' : ''}>${icon(ic)}<span>${label}</span>${href === 'review.html' ? '<span class="count hidden" id="pending-count"></span>' : ''}</a>`).join('')}`).join('')}</nav>
      <div class="side-foot">
        <a class="side-card" href="dashboard.html" title="Open the dashboard">
          <div class="side-title"><span class="live-dot"></span>Fleet health</div>
          <div class="health-bar" id="health-bar"><i class="h-ok"></i><i class="h-watch"></i><i class="h-crit"></i></div>
          <div class="health-legend">
            <span><b class="g" id="h-ok">–</b> healthy</span><span><b class="a" id="h-watch">–</b> watch</span><span><b class="r" id="h-crit">–</b> critical</span>
          </div>
        </a>
        <a class="side-card" href="linemen.html" title="Open the field team">
          <div class="side-title"><span class="live-dot"></span>Linemen on duty</div>
          <div id="duty"><div class="duty-empty">Loading…</div></div>
        </a>
        <div class="side-note">TX-ELE-01 · TechXpress Hackathon 2026</div>
      </div>
    </aside>
    <div class="scrim" id="scrim"></div>
    <div class="app-main">
      <header class="topbar">
        <button class="btn btn-ghost icon-btn menu-btn" aria-label="Open menu">${icon('menu')}</button>
        <div><div class="topbar-crumb">Bidyut Rakshak</div><div class="topbar-title">${esc(title || TITLES[active] || 'Transformer')}</div></div>
        <div class="topbar-actions">
          <button type="button" class="btn btn-ghost" id="sign-out" title="Sign out of Bidyut Rakshak">Sign out</button>
          <div class="theme-toggle" role="group" aria-label="Colour theme">
            <button type="button" data-theme-set="dark" aria-pressed="false" title="Dark theme">${icon('moon')}<span>Dark</span></button>
            <button type="button" data-theme-set="light" aria-pressed="false" title="Light theme">${icon('sun')}<span>Light</span></button>
          </div>
        </div>
      </header>
    </div>`
  document.body.prepend(app)
  if (main) $('.app-main', app).append(main)

  $('#sign-out', app).onclick = async () => {
    try { await fetch(API_BASE + '/api/admin/logout', { method: 'POST', credentials: 'same-origin', cache: 'no-store' }) } catch {}
    location.replace('/admin-login.html')
  }
  // A page restored with Back after signing out must not show old data: reload, and the server decides.
  window.addEventListener('pageshow', (e) => { if (e.persisted) location.reload() })

  setTheme(getTheme())
  app.querySelectorAll('[data-theme-set]').forEach((b) => (b.onclick = () => setTheme(b.dataset.themeSet)))
  const closeNav = () => document.body.classList.remove('nav-open')
  $('.menu-btn', app).onclick = () => document.body.classList.add('nav-open')
  $('#scrim', app).onclick = closeNav

  let offline = false
  poll(async () => {
    latestStats = await api.stats()
    statsListeners.forEach((fn) => fn(latestStats))
    renderHealth(latestStats)
    offline = false
  }, POLL_MS, () => {
    // No status box any more: warn once with a toast while the server is unreachable.
    if (!offline) toast('Cannot reach the server. Retrying…', 'error')
    offline = true
  })

  // Linemen on duty (sidebar): on a job = has an open ticket.
  poll(async () => renderDuty(await api.linemen()), POLL_MS * 2, () => {})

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


// ------------------------------------------------------------------ motion helpers
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches

/** Animate a number in `el` from its current value to `to` (keeps decimals / suffix). */
export function countUp(el, to, { decimals = 0, suffix = '', ms = 900 } = {}) {
  if (!el) return
  const from = Number(el.dataset.v ?? 0)
  el.dataset.v = to
  const fmt = (v) => `${Number(v).toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}${suffix}`
  if (REDUCED || from === to) { el.textContent = fmt(to); return }
  const t0 = performance.now()
  const tick = (now) => {
    const p = Math.min(1, (now - t0) / ms)
    const eased = 1 - Math.pow(1 - p, 3)
    el.textContent = fmt(from + (to - from) * eased)
    if (p < 1) requestAnimationFrame(tick)
  }
  requestAnimationFrame(tick)
}

/** Fade sections in as they scroll into view; `onShow(el)` runs once per element. */
export function reveal(selector, onShow) {
  const els = [...document.querySelectorAll(selector)]
  if (REDUCED || !('IntersectionObserver' in window)) { els.forEach((el) => { el.classList.add('in'); onShow?.(el) }); return }
  const io = new IntersectionObserver((entries) => entries.forEach((e) => {
    if (!e.isIntersecting) return
    e.target.classList.add('in')
    onShow?.(e.target)
    io.unobserve(e.target)
  }), { threshold: 0.15 })
  els.forEach((el) => { el.classList.add('reveal'); io.observe(el) })
}


// Ripple from the click point on every button (styles: .ripple in style.css).
if (!REDUCED) document.addEventListener('pointerdown', (e) => {
  const btn = e.target.closest('.btn')
  if (!btn || btn.disabled) return
  const r = btn.getBoundingClientRect()
  const size = Math.max(r.width, r.height)
  const dot = document.createElement('span')
  dot.className = 'ripple'
  dot.style.cssText = `width:${size}px;height:${size}px;left:${e.clientX - r.left - size / 2}px;top:${e.clientY - r.top - size / 2}px`
  btn.append(dot)
  dot.addEventListener('animationend', () => dot.remove())
})

/** Play the approve / reject / escalate animation on a review card, then fold it away. Resolves when done. */
export function decisionAnimation(card, decision) {
  const cfg = {
    approve: { cls: 'approved', c: 'var(--green)', msg: 'Repair approved', sub: 'Ticket closed · transformer back to normal', path: 'M5 13l4.5 4.5L19 7' },
    reject: { cls: 'rejected', c: 'var(--red)', msg: 'Photo rejected', sub: 'Lineman asked to retake the photo', path: 'M6 6l12 12M18 6L6 18' },
    escalate: { cls: 'escalated', c: 'var(--amber)', msg: 'Escalated', sub: 'Sent to the engineer for review', path: 'M12 19V5M5 12l7-7 7 7' },
  }[decision]
  card.classList.add('decided', cfg.cls)
  const ov = document.createElement('div')
  ov.className = 'decision-overlay'
  ov.style.setProperty('--c', cfg.c)
  ov.innerHTML = `<div class="ring"><svg viewBox="0 0 24 24" fill="none" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="${cfg.path}"/></svg></div>
    <div class="msg">${cfg.msg}</div><div class="sub">${cfg.sub}</div>`
  card.append(ov)
  if (decision === 'approve' && !REDUCED) {
    const colours = ['var(--green)', 'var(--accent)', 'var(--amber)', 'var(--accent-2)', 'var(--sky)']
    for (let i = 0; i < 36; i++) {
      const p = document.createElement('span')
      p.className = 'confetti'
      const angle = Math.random() * Math.PI * 2
      const dist = 90 + Math.random() * 170
      p.style.cssText = `background:${colours[i % colours.length]};--dx:${Math.cos(angle) * dist}px;--dy:${Math.sin(angle) * dist - 40}px;--rot:${Math.random() * 720 - 360}deg;animation-delay:${Math.random() * 0.15}s`
      card.append(p)
    }
  }
  return new Promise((done) => {
    setTimeout(() => {
      card.style.maxHeight = card.offsetHeight + 'px'
      requestAnimationFrame(() => card.classList.add('fold'))
      setTimeout(() => { card.remove(); done() }, REDUCED ? 0 : 480)
    }, REDUCED ? 300 : 1700)
  })
}


// ------------------------------------------------------------------ sidebar cards
function renderHealth(s) {
  const crit = s.critical || 0, watch = s.watch || 0, total = s.monitored || 0
  const ok = Math.max(0, total - crit - watch)
  const pct = (n) => (total ? (n / total) * 100 : 0)
  const bar = $('#health-bar')
  if (!bar) return
  const [a, b, c] = bar.children
  a.style.width = pct(ok) + '%'; b.style.width = pct(watch) + '%'; c.style.width = pct(crit) + '%'
  bar.classList.toggle('alarm', crit > 0)
  countUp($('#h-ok'), ok); countUp($('#h-watch'), watch); countUp($('#h-crit'), crit)
}

const LANG_LABEL = { odia: 'ଓଡ଼ିଆ', hindi: 'हिन्दी', english: 'English' }
function renderDuty(list) {
  const box = $('#duty')
  if (!box) return
  box.innerHTML = list.map((l) => {
    const initials = esc(l.name.split(' ').map((p) => p[0]).join('').slice(0, 2))
    const state = !l.linked ? ['off', 'Offline'] : l.open_tickets > 0 ? ['busy', `On job${l.open_tickets > 1 ? ` ·${l.open_tickets}` : ''}`] : ['free', 'Free']
    return `<div class="duty-row">
      <span class="duty-av">${initials}</span>
      <span class="duty-who"><b>${esc(l.name)}</b><small>${esc(l.base_village)} · ${LANG_LABEL[l.language] || esc(l.language)}</small></span>
      <span class="duty-state ${state[0]}" title="${!l.linked ? 'Not linked to Telegram yet' : l.open_tickets + ' open ticket(s)'}"><i></i>${state[1]}</span>
    </div>`
  }).join('') || '<div class="duty-empty">No linemen yet.</div>'
}
