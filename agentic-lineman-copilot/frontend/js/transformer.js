import { $, api, badge, esc, fix, initShell, meter, poll, riskBar, sparkline, toast, weatherBanner } from './common.js'

initShell('')

const id = new URLSearchParams(location.search).get('id') || 'TX-482'

// key, label, unit, warning threshold (matches backend/app/risk.py "normal" levels)
const SIGNALS = [
  ['oil_temp', 'Oil temperature', '°C', 70],
  ['load_current', 'Load current', 'A', null], // warning = rated current, filled in below
  ['h2', 'Hydrogen H₂', 'ppm', 100],
  ['ch4', 'Methane CH₄', 'ppm', 80],
  ['c2h4', 'Ethylene C₂H₄', 'ppm', 60],
  ['c2h2', 'Acetylene C₂H₂', 'ppm', 2],
  ['pd_level', 'Partial discharge', 'pC', 150],
  ['moisture_ppm', 'Moisture in oil', 'ppm', 20],
]

$('#signals').innerHTML = SIGNALS.map(([k, label]) => `
  <div class="card signal">
    <div class="signal-head"><span class="small muted">${label}</span><span class="signal-value" id="v-${k}">–</span></div>
    <div id="c-${k}"></div>
    <div class="tiny dim" id="src-${k}"></div>
  </div>`).join('')

let tx = null

async function refresh() {
  const [t, history] = await Promise.all([api.transformer(id), api.history(id)])
  tx = t
  document.title = `${t.id} · Bidyut Rakshak`
  $('#title').innerHTML = `<span class="mono cyan">${esc(t.id)}</span> · ${esc(t.name)}`
  $('#status-badge').innerHTML = badge(t.status)
  $('#fault-tag').innerHTML = t.active_fault ? `<span class="badge b-red">Test condition: ${esc(t.active_fault)}</span>` : ''
  $('#subtitle').textContent = `${t.village} · ${t.capacity_kva} kVA · ${t.consumers_served} consumers · ${t.lat.toFixed(4)}, ${t.lng.toFixed(4)}${t.agri_feeder ? ' · agricultural feeder' : ''}`
  $('#meter').innerHTML = meter(t.failure_prob_30d, 'derived from risk score')
  $('#riskbar').innerHTML = riskBar(t.risk_score)
  $('#fault').textContent = t.likely_fault
  $('#explanation').textContent = t.explanation
  $('#reasons').innerHTML = t.reasons.map((r) => `<li>${esc(r)}</li>`).join('')
  const c = t.weather
  $('#wx-now').textContent = c ? `Now: gusts ${Math.round(c.gust_now ?? 0)} km/h · next 48 h: gusts up to ${Math.round(c.max_gust)} km/h, rain up to ${Math.round(c.rain_24h)} mm in 24 h${c.thunder ? ', thunderstorms' : ''}` : ''
  $('#ticket-link').innerHTML = t.open_ticket_id
    ? `Open ticket #${t.open_ticket_id} · <a href="pipeline.html">view work order →</a>` : ''

  for (const [k, , unit, warnDefault] of SIGNALS) {
    const warn = k === 'load_current' ? t.rated_current : warnDefault
    const value = t[k] ?? 0
    const hot = warn != null && value > warn
    const el = $(`#v-${k}`)
    el.innerHTML = `${fix(value, value < 10 ? 2 : 1)} <span class="tiny dim">${unit}</span>`
    el.style.color = hot ? 'var(--red)' : 'var(--text)'
    const src = (t.data_source || []).find((d) => d.signals.includes(k))
    $(`#src-${k}`).innerHTML = src
      ? `Real · <a href="${esc(src.url)}" target="_blank" rel="noopener">${esc(src.dataset)}</a> · ${esc(src.timestamp.slice(0, 16))}`
      : ''
    $(`#c-${k}`).innerHTML = sparkline(history.map((h) => h[k]), { warn, color: hot ? 'var(--red)' : 'var(--accent)', id: k })
  }
}

poll(async () => {
  const w = await api.weather()
  $('#weather').innerHTML = weatherBanner(w, id)
}, 30000)

poll(refresh, 3000, (e) => { $('#title').textContent = `Could not load ${id}: ${e.message}` })

$('#fault-buttons').addEventListener('click', async (e) => {
  const btn = e.target.closest('button')
  if (!btn || !tx) return
  const buttons = [...$('#fault-buttons').querySelectorAll('button')]
  buttons.forEach((b) => (b.disabled = true))
  try {
    if (btn.dataset.reset !== undefined) {
      await api.reset(tx.id)
      toast(`${tx.id} reset to normal`, 'ok')
    } else {
      await api.injectFault(tx.id, btn.dataset.fault)
      toast(`${btn.textContent.replace('⚡', '').trim()} injected on ${tx.id}. Watch the risk climb.`, 'ok')
    }
    refresh()
  } catch (err) {
    toast(err.message, 'error')
  } finally {
    buttons.forEach((b) => (b.disabled = false))
  }
})
