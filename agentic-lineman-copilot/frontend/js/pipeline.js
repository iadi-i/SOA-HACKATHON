import { $, api, badge, esc, fmtClock, fmtTime, initShell, poll } from './common.js'

initShell('pipeline.html')

const AGENTS = [
  ['Risk assessment', '01', 'Scores sensor data and identifies the likely fault'],
  ['Maintenance planning', '02', 'Prioritizes risk, consumers, distance and season'],
  ['Work order', '03', 'Creates the ticket, tools and spares list'],
  ['Field notification', '04', 'Sends the instruction in Odia or Hindi'],
  ['Repair verification', '05', 'Submits field photos for human review'],
]
const AGENT_COLORS = {
  'Risk Agent': 'var(--red)', 'Planner Agent': 'var(--violet)', 'Work-Order Agent': 'var(--amber)', 'Messaging Agent': 'var(--sky)',
  'Verification Agent': 'var(--green)', Reviewer: 'var(--accent)', Simulator: 'var(--muted)', Telegram: 'var(--sky)',
}

// Flow boxes
$('#flow').innerHTML = AGENTS.map(([name, icon, desc], i) => `
  <div class="agent" id="agent-${i}"><div class="head"><span>${icon}</span>${name}<span class="tick">✓</span></div><div class="desc">${desc}</div></div>
  ${i < AGENTS.length - 1 ? `<span class="arrow" id="arrow-${i}">→</span>` : ''}`).join('')

let runId = null
let ticketId = null
let ticket = null
let shown = 0       // how many agent boxes are lit
let target = 0      // how many should be lit

// Light the boxes one at a time so the flow visibly runs in sequence.
setInterval(() => {
  if (shown < target) shown++
  else if (shown > target) shown = target
  AGENTS.forEach((_, i) => {
    const el = $(`#agent-${i}`)
    el.classList.toggle('done', runId && i < shown)
    el.classList.toggle('active', !!runId && i === shown && shown < AGENTS.length)
    $(`#arrow-${i}`)?.classList.toggle('lit', i < shown)
  })
}, 650)

async function refresh() {
  const [logs, queue] = await Promise.all([api.agentLog(100), api.queue()])

  // Latest run and its ticket
  const latest = logs.find((l) => l.run_id)
  if (latest && latest.run_id !== runId) { runId = latest.run_id; shown = 0 }
  const runLogs = runId ? logs.filter((l) => l.run_id === runId) : []
  ticketId = runLogs.find((l) => l.ticket_id)?.ticket_id ?? null
  ticket = ticketId ? await api.ticket(ticketId) : null

  const steps = new Set(runLogs.map((l) => l.step))
  const photoDone = ticket && ['pending_review', 'closed', 'escalated'].includes(ticket.status)
  target = runId ? [1, 2, 3, 4].filter((s) => steps.has(s)).length + (photoDone ? 1 : 0) : 0

  $('#no-run').classList.toggle('hidden', !!runId)
  $('#run-label').textContent = runId ? `· run ${runId} · ${latest.transformer_id}` : ''
  $('#closed-label').textContent = ticket?.status === 'closed' ? '✓ Human reviewer approved — ticket closed' : ''

  renderQueue(queue)
  renderLog(logs)
  renderWorkOrder()
}

function renderQueue(queue) {
  $('#queue').innerHTML = !queue.length ? '<div class="empty">All transformers healthy, nothing to schedule.</div>'
    : queue.map((q) => `
      <div class="queue-item">
        <span class="queue-rank">#${q.rank}</span>
        <div style="flex:1">
          <div class="row" style="gap:8px">
            <span class="mono" style="font-weight:600">${esc(q.transformer_id)}</span><span class="muted">${esc(q.village)}</span>
            ${badge(q.status)} ${q.has_open_ticket ? '<span class="tiny" style="color:var(--sky)">ticket open</span>' : ''}
            <span class="mono small" style="margin-left:auto">score ${q.score}</span>
          </div>
          <div class="tiny muted">${esc(q.likely_fault)} · ${esc(q.reason)} → ${esc(q.lineman_name)}</div>
        </div>
      </div>`).join('')
}

function renderLog(logs) {
  $('#log').innerHTML = logs.length ? logs.map((l) => `
    <div class="log-line ${l.run_id && l.run_id === runId ? '' : 'old'}">
      <span class="t">${fmtClock(l.created_at)}</span>
      <span class="a" style="color:${AGENT_COLORS[l.agent] || 'var(--text-2)'}">[${esc(l.agent)}]</span>
      <span style="color:var(--text-2)">${esc(l.message)}</span>
    </div>`).join('') : '<div class="dim">Log is empty.</div>'
}

// ---------------------------------------------------------------- work order
function workOrderHtml(t) {
  const rows = [
    ['Work order', t.wo_number], ['Date', fmtTime(t.created_at)], ['Priority', t.priority],
    ['Transformer', `${t.transformer_id} · ${t.transformer?.village}`], ['Location', `${t.transformer?.lat}, ${t.transformer?.lng}`],
    ['Consumers served', t.transformer?.consumers_served], ['Likely fault', t.likely_fault],
    ['Risk at creation', `${Math.round(t.risk_at_creation)} / 100`], ['Assigned lineman', t.lineman?.name],
  ]
  const local = t.messages?.[{ hindi: 'hi', odia: 'or', english: 'en' }[t.language] || 'or'] || ''
  return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(t.wo_number)}</title>
<style>body{font-family:system-ui,sans-serif;padding:32px;color:#111}table{border-collapse:collapse;width:100%;margin:16px 0}
td{border:1px solid #ccc;padding:8px}td:first-child{font-weight:600;width:200px;background:#f4f6f8}.msg{white-space:pre-wrap;border:1px solid #ccc;padding:12px;border-radius:6px}</style>
</head><body><h1 style="margin:0">Odisha DISCOM — Work Order</h1><div>Bidyut Rakshak</div>
<table>${rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('')}</table>
<h3>Tools and spares to carry</h3><ul>${t.tools_and_spares.map((x) => `<li>☐ ${esc(x)}</li>`).join('')}</ul>
<h3>Instruction sent to lineman</h3><div class="msg">${esc(local)}\n\n${esc(t.messages?.en || '')}</div>
<p style="margin-top:32px">Lineman signature: ____________________ &nbsp; Reviewer: ____________________</p></body></html>`
}

function renderWorkOrder() {
  const t = ticket
  if (!t) { $('#workorder').innerHTML = ''; return }
  const tr = t.transformer || {}
  $('#workorder').innerHTML = `
    <div class="card">
      <div class="spread">
        <div><div class="card-title" style="margin-bottom:4px">Generated work order</div><div class="mono white" style="font-size:1.25rem">${esc(t.wo_number)}</div></div>
        <div class="row" style="gap:6px">${badge(t.priority)} ${badge(t.status)}</div>
      </div>
      <dl class="kv">
        <dt>Transformer</dt><dd class="mono cyan">${esc(t.transformer_id)}</dd>
        <dt>Location</dt><dd><a target="_blank" rel="noopener" href="https://www.openstreetmap.org/?mlat=${tr.lat}&mlon=${tr.lng}#map=15/${tr.lat}/${tr.lng}">${esc(tr.village)} ↗</a></dd>
        <dt>Likely fault</dt><dd class="amber">${esc(t.likely_fault)}</dd>
        <dt>Date</dt><dd>${fmtTime(t.created_at)}</dd>
        <dt>Lineman</dt><dd>${esc(t.lineman?.name)} ${t.lineman?.linked ? '' : '<span class="amber">(not on Telegram)</span>'}</dd>
      </dl>
      <div class="small muted">Tools & spares to carry</div>
      <ul class="small" style="list-style:none;padding:0;margin:6px 0 0">${t.tools_and_spares.map((x) => `<li>☐ ${esc(x)}</li>`).join('')}</ul>
      <div class="row" style="margin-top:16px">
        <button class="btn btn-ghost" id="wo-print">🖨 Print</button>
        <button class="btn btn-ghost" id="wo-download">⬇ Download</button>
      </div>
    </div>`
  $('#wo-print').onclick = () => {
    const w = window.open('', '_blank')
    if (!w) return
    w.document.write(workOrderHtml(t))
    w.document.close()
    w.focus()
    w.print()
  }
  $('#wo-download').onclick = () => {
    const url = URL.createObjectURL(new Blob([workOrderHtml(t)], { type: 'text/html' }))
    Object.assign(document.createElement('a'), { href: url, download: `${t.wo_number}.html` }).click()
    URL.revokeObjectURL(url)
  }
}

poll(refresh)
