import { $, api, badge, countUp, esc, fix, initShell, onStats, poll, riskBar } from './common.js'

initShell('dashboard.html')

onStats((s) => {
  countUp($('#s-monitored'), s.monitored)
  countUp($('#s-critical'), s.critical)
  $('#s-watch').textContent = `${s.watch} on watch`
  countUp($('#s-open'), s.open_tickets)
  $('#s-pending').textContent = `${s.pending_review} waiting for review`
  countUp($('#s-closed'), s.closed_today)
})

poll(async () => {
  const txs = await api.transformers()
  $('#tx-body').innerHTML = txs.map((t) => `
    <tr class="clickable ${t.status === 'Critical' ? 'crit' : ''}" data-id="${esc(t.id)}">
      <td class="mono cyan" style="font-weight:600">${esc(t.id)}</td>
      <td>${esc(t.village)}</td>
      <td class="num">${t.capacity_kva} kVA</td>
      <td class="num">${t.consumers_served}</td>
      <td class="num ${t.oil_temp > 90 ? 'red' : t.oil_temp > 75 ? 'amber' : ''}">${fix(t.oil_temp)} °C</td>
      <td class="num ${t.load_current > t.rated_current ? 'amber' : ''}">${fix(t.load_current, 0)} A <span class="dim">/ ${fix(t.rated_current, 0)}</span></td>
      <td>${riskBar(t.risk_score)}</td>
      <td style="color:var(--text-2)">${t.likely_fault === 'None' ? '—' : esc(t.likely_fault)}</td>
      <td>${badge(t.status)}</td>
    </tr>`).join('')
})

$('#tx-body').addEventListener('click', (e) => {
  const row = e.target.closest('tr[data-id]')
  if (row) location.href = `transformer.html?id=${encodeURIComponent(row.dataset.id)}`
})
