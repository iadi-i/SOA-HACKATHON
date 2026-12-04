// Admin dashboard. Every number comes from /api/admin/* which checks the admin session on the
// server; this script only displays it. Any 401/403 sends the browser back to the login page.
const $ = (s) => document.querySelector(s)
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ESC[c])
const fix = (n, d = 1) => (n == null ? '–' : Number(n).toFixed(d))
const time = (iso) => (iso ? new Date(iso).toLocaleTimeString() : '')
const dateTime = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) : '–')
const riskColor = (r) => (r >= 70 ? 'var(--red)' : r >= 40 ? 'var(--amber)' : 'var(--green)')
const STATUS = { Healthy: 'b-green', Watch: 'b-amber', Critical: 'b-red' }

function toLogin() { location.replace('/admin-login.html') }

async function call(path, method = 'GET') {
  const res = await fetch(path, {
    method, credentials: 'same-origin', cache: 'no-store',
    headers: method === 'GET' ? {} : { 'Content-Type': 'application/json' },
  })
  if (res.status === 401 || res.status === 403) { toLogin(); throw new Error('signed out') }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${res.status})`)
  return data
}

// Back/forward cache: a page restored after logout must re-check the session, not show old data.
window.addEventListener('pageshow', (e) => { if (e.persisted) location.reload() })
document.addEventListener('visibilitychange', () => { if (!document.hidden) call('/api/admin/me').catch(() => {}) })

function render(d) {
  const s = d.summary
  $('#k-monitored').textContent = s.monitored
  $('#k-mix').textContent = `${s.healthy} healthy · ${s.watch} watch · ${s.critical} critical`
  $('#k-high').textContent = s.high_risk
  $('#k-trigger').textContent = `risk ≥ ${s.risk_trigger}`
  $('#k-prob').textContent = s.max_failure_prob == null ? '–' : `${fix(s.max_failure_prob)}%`
  $('#k-avg').textContent = fix(s.avg_risk)
  $('#k-avg').style.color = riskColor(s.avg_risk || 0)
  $('#k-faults').textContent = s.faults_detected
  $('#k-active').textContent = `${s.active_faults} active test fault(s)`
  $('#k-open').textContent = s.open_tickets
  $('#k-review').textContent = `${s.pending_review} pending review · ${s.escalated} escalated`

  $('#tx-body').innerHTML = d.transformers.map((t) => `
    <tr class="clickable ${t.status === 'Critical' ? 'crit' : ''}" data-id="${esc(t.id)}">
      <td class="mono cyan" style="font-weight:600">${esc(t.id)}</td>
      <td>${esc(t.village)}<div class="tiny dim">${t.capacity_kva} kVA · ${esc(t.data)}</div></td>
      <td><span class="prob" style="color:${riskColor(t.risk_score)}">${fix(t.risk_score)}</span></td>
      <td><span class="prob" style="color:${riskColor(t.failure_prob_30d)}">${fix(t.failure_prob_30d)}%</span></td>
      <td style="color:var(--text-2)">${t.likely_fault === 'None' ? '—' : esc(t.likely_fault)}${t.active_fault ? `<div class="tiny amber">test: ${esc(t.active_fault)}</div>` : ''}</td>
      <td class="num ${t.oil_temp > 90 ? 'red' : t.oil_temp > 75 ? 'amber' : ''}">${fix(t.oil_temp)} °C</td>
      <td class="num ${t.load_current > t.rated_current ? 'amber' : ''}">${fix(t.load_current, 0)} <span class="dim">/ ${fix(t.rated_current, 0)} A</span></td>
      <td class="num">${fix(t.h2, 0)} / ${fix(t.c2h2, 1)}</td>
      <td class="num">${fix(t.moisture_ppm, 0)} ppm</td>
      <td class="num">${fix(t.pd_level, 0)} pC</td>
      <td>${t.weather_hazard ? `<span class="badge ${t.weather_severity === 'severe' ? 'b-red' : t.weather_severity === 'warning' ? 'b-amber' : 'b-sky'}">${esc(t.weather_hazard.replace('_', ' '))}</span>` : '<span class="dim">—</span>'}</td>
      <td><span class="badge ${STATUS[t.status] || 'b-slate'}">${esc(t.status)}</span></td>
    </tr>`).join('') || '<tr><td colspan="12" class="dim" style="text-align:center;padding:24px">No transformers</td></tr>'

  const flagged = d.transformers.filter((t) => t.status !== 'Healthy' || t.reasons.length)
  $('#faults').innerHTML = flagged.length ? flagged.slice(0, 8).map((t) => `
    <div class="fault-item">
      <div class="spread"><div><b class="mono cyan">${esc(t.id)}</b> · ${esc(t.village)}</div>
        <div><span class="badge ${STATUS[t.status] || 'b-slate'}">${esc(t.status)}</span>
          <span class="prob" style="color:${riskColor(t.failure_prob_30d)};margin-left:8px">${fix(t.failure_prob_30d)}% / 30 d</span></div></div>
      <div class="small" style="margin-top:4px"><b>${esc(t.likely_fault)}</b> · <span class="muted">${esc(t.explanation)}</span></div>
      ${t.reasons.length ? `<ul>${t.reasons.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
      ${t.open_ticket_id ? `<div class="tiny dim" style="margin-top:4px">Ticket #${t.open_ticket_id} open</div>` : ''}
    </div>`).join('') : '<div class="small green">✓ No transformer is flagged. All readings are within normal limits.</div>'

  const w = d.weather
  const places = (w.district?.places || []).map((p) => `<span class="chip" style="margin:0 6px 6px 0;display:inline-block">${esc(p.name)} ${p.temp == null ? '' : Math.round(p.temp) + '°C'} · ${esc(p.condition || '')}</span>`).join('')
  $('#weather').innerHTML = `
    ${!w.enabled ? '<div class="small dim">Weather watch is turned off.</div>' :
      w.alerts.length ? w.alerts.map((a) => `<div class="fault-item"><b class="${a.severity === 'severe' ? 'red' : 'amber'}">${esc(a.title)}${a.test ? ' (TEST)' : ''}</b>
        <div class="tiny muted">${a.transformers.length} transformer(s) · gusts ${Math.round(a.max_gust)} km/h · rain ${Math.round(a.rain_24h)} mm/24 h · ${a.notified.length} lineman alert(s) sent</div></div>`).join('')
      : '<div class="small green">✓ No cyclone, storm or heavy-rain alert in the next 48 h.</div>'}
    <div style="margin-top:10px">${places}</div>
    <div class="tiny dim">Last checked ${w.checked_at ? dateTime(w.checked_at) : 'not yet'} · ${esc(w.source || '')}</div>`

  const sys = d.system
  $('#system').innerHTML = [
    ['Database', sys.database], ['Photos', sys.photos], ['Telegram bot', sys.telegram],
    ['Real-data signals', sys.real_data.length ? sys.real_data.join(', ') : 'simulated'],
    ['Linemen linked', `${s.linemen_linked} of ${s.linemen}`], ['Admin auth', sys.auth_provider === 'supabase' ? 'Supabase Auth' : 'Local (scrypt)'],
  ].map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')

  $('#activity').innerHTML = d.activity.map((l) => `<div class="log-line"><span class="t">${time(l.created_at)}</span><span class="a cyan">${esc(l.agent)}</span><span>${esc(l.message)}</span></div>`).join('') || '<div class="dim">No activity yet.</div>'
  $('#updated').textContent = `Updated ${new Date().toLocaleTimeString()}`
}

async function refresh() {
  try { render(await call('/api/admin/overview')) } catch (e) { if (e.message !== 'signed out') $('#updated').textContent = `Retrying… (${e.message})` }
}
async function refreshAudit() {
  try {
    const rows = await call('/api/admin/audit')
    $('#audit').innerHTML = rows.map((r) => `<div class="log-line"><span class="t">${dateTime(r.created_at)}</span>
      <span class="a audit-ev ${/fail|denied|blocked|limit/.test(r.event) ? 'red' : r.event === 'login_success' ? 'green' : 'cyan'}">${esc(r.event)}</span>
      <span>${esc(r.email || '')} <span class="dim">${esc(r.ip || '')} ${esc(r.detail || '')}</span></span></div>`).join('') || '<div class="dim">No entries.</div>'
  } catch {}
}

call('/api/admin/me').then((me) => { $('#who').textContent = me.email }).catch(() => {})
refresh(); refreshAudit()
setInterval(refresh, 5000)
setInterval(refreshAudit, 20000)

$('#tx-body').addEventListener('click', (e) => {
  const row = e.target.closest('tr[data-id]')
  if (row) location.href = `/transformer.html?id=${encodeURIComponent(row.dataset.id)}`
})

$('#logout').addEventListener('click', async (e) => {
  e.currentTarget.disabled = true
  try { await fetch('/api/admin/logout', { method: 'POST', credentials: 'same-origin', cache: 'no-store' }) } catch {}
  toLogin()
})

$('#reset-all').addEventListener('click', async (e) => {
  const btn = e.currentTarget
  if (!confirm('Clear every injected test fault and return all transformers to normal readings?')) return
  btn.disabled = true
  try { const r = await call('/api/admin/transformers/reset-all', 'POST'); await refresh(); alert(`${r.reset} transformers reset.`) }
  catch (err) { if (err.message !== 'signed out') alert(err.message) }
  finally { btn.disabled = false }
})

$('#revoke').addEventListener('click', async (e) => {
  const btn = e.currentTarget
  btn.disabled = true
  try { await call('/api/admin/sessions/revoke-others', 'POST'); refreshAudit() } catch {}
  finally { btn.disabled = false }
})
