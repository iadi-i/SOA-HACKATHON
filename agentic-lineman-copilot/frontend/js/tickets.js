import { $, api, badge, esc, fmtTime, initShell, lightbox, photoUrl, poll, simulatePhotoButton } from './common.js'

initShell('tickets.html')

const FILTERS = ['all', 'assigned', 'awaiting_photo', 'pending_review', 'retake', 'escalated', 'closed']
let filter = 'all'
let openId = null

$('#filters').innerHTML = FILTERS.map((f) => `<button class="btn btn-ghost ${f === filter ? 'active' : ''}" data-f="${f}">${f.replace('_', ' ')}</button>`).join('')
$('#filters').addEventListener('click', (e) => {
  const b = e.target.closest('[data-f]')
  if (!b) return
  filter = b.dataset.f
  $('#filters').querySelectorAll('button').forEach((x) => x.classList.toggle('active', x === b))
  refresh()
})

async function refresh() {
  const list = await api.tickets(filter === 'all' ? '' : filter)
  $('#rows').innerHTML = list.length ? list.map((t) => `
    <tr class="clickable" data-id="${t.id}">
      <td class="mono">${esc(t.wo_number)}</td>
      <td><span class="mono cyan">${esc(t.transformer_id)}</span> <span class="muted">${esc(t.transformer?.village)}</span></td>
      <td>${esc(t.likely_fault)}</td>
      <td>${badge(t.priority)}</td>
      <td>${esc(t.lineman?.name)}</td>
      <td>${badge(t.status)}</td>
      <td class="muted">${fmtTime(t.updated_at)}</td>
    </tr>`).join('')
    : `<tr><td colspan="7" style="text-align:center;padding:24px" class="muted">No tickets${filter !== 'all' ? ` with status "${filter}"` : ''}.</td></tr>`
  if (openId) renderDrawer(openId)
}

$('#rows').addEventListener('click', (e) => {
  const row = e.target.closest('tr[data-id]')
  if (row) { openId = Number(row.dataset.id); renderDrawer(openId, true) }
})

let drawerSig = ''
async function renderDrawer(id, force = false) {
  const t = await api.ticket(id)
  const sig = JSON.stringify([t.status, t.photo_url, t.history.length])
  if (!force && sig === drawerSig && $('.overlay')) return
  drawerSig = sig
  document.querySelectorAll('.overlay').forEach((o) => o.remove())

  const overlay = document.createElement('div')
  overlay.className = 'overlay'
  overlay.innerHTML = `
    <aside class="drawer stack">
      <div class="spread"><div class="mono white" style="font-size:1.25rem">${esc(t.wo_number)}</div>
        <button class="btn btn-ghost" data-close aria-label="Close">✕</button></div>
      <div class="row" style="gap:6px">${badge(t.status)} ${badge(t.priority)}</div>
      <dl class="kv" style="grid-template-columns:110px 1fr">
        <dt>Transformer</dt><dd class="mono cyan">${esc(t.transformer_id)}</dd>
        <dt>Village</dt><dd>${esc(t.transformer?.village)}</dd>
        <dt>Likely fault</dt><dd class="amber">${esc(t.likely_fault)}</dd>
        <dt>Lineman</dt><dd>${esc(t.lineman?.name)} (${esc(t.language)})</dd>
        <dt>Created</dt><dd>${fmtTime(t.created_at)}</dd>
      </dl>
      <div><div class="label-small">Tools & spares</div><div class="small">${t.tools_and_spares.map(esc).join(' · ')}</div></div>
      <div id="drawer-photo"></div>
      ${t.ai_suggestion ? `<div class="small">AI pre-check: <b>${esc(t.ai_suggestion.label)}</b> (${Math.round(t.ai_suggestion.confidence * 100)}%)</div>` : ''}
      ${t.reviewer_note ? `<div class="small">Reviewer note: "${esc(t.reviewer_note)}"</div>` : ''}
      <div class="small" style="background:var(--bg);border-radius:8px;padding:12px;color:#cbd5e1">${esc(t.message_text)}</div>
      <div><div class="label-small" style="margin-bottom:8px">History</div>
        <ol class="timeline">${t.history.map((h) => `<li><div>${esc(h.event.replace('status:', '→ '))} ${h.detail ? `<span class="muted">· ${esc(h.detail)}</span>` : ''}</div>
          <div class="tiny dim">${fmtTime(h.created_at)}</div></li>`).join('')}</ol></div>
    </aside>`
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay || e.target.closest('[data-close]')) { overlay.remove(); openId = null }
  })
  const photoBox = overlay.querySelector('#drawer-photo')
  if (t.photo_url) {
    const img = Object.assign(document.createElement('img'), { src: photoUrl(t.photo_url), alt: 'Repair photo' })
    img.onclick = () => lightbox(photoUrl(t.photo_url))
    photoBox.append(img)
  } else if (['assigned', 'awaiting_photo', 'retake'].includes(t.status)) {
    photoBox.append(simulatePhotoButton(t.id, () => renderDrawer(t.id, true)))
  }
  document.body.append(overlay)
}

poll(refresh)
