import { $, api, badge, esc, fmtTime, getPin, initShell, lightbox, photoUrl, poll, setPin, simulatePhotoButton, toast } from './common.js'

initShell('review.html')

const AI_TONE = { 'looks fixed': 'green', unclear: 'amber', 'problem visible': 'red' }
const cards = new Map() // ticket id -> card element (kept so a half-typed note isn't wiped by polling)
let waitingSig = ''
let stopPoll = null

function showLogin() {
  $('#login').classList.remove('hidden')
  $('#queue-view').classList.add('hidden')
  stopPoll?.()
  $('#pin').focus()
}

function showQueue() {
  $('#login').classList.add('hidden')
  $('#queue-view').classList.remove('hidden')
  stopPoll = poll(refresh)
}

$('#login').addEventListener('submit', async (e) => {
  e.preventDefault()
  const pin = $('#pin').value
  if (!pin) return
  try {
    await api.verifyPin(pin)
    setPin(pin)
    $('#pin').value = ''
    showQueue()
  } catch (err) {
    $('#pin-error').textContent = err.message
  }
})
$('#pin').addEventListener('input', () => ($('#pin-error').textContent = ''))
$('#lock').onclick = () => { setPin(null); showLogin() }

function reviewCard(t) {
  const el = document.createElement('div')
  el.className = 'card review-card fade-in'
  const ai = t.ai_suggestion
  const src = photoUrl(t.photo_url)
  el.innerHTML = `
    <button class="photo-btn" type="button"><img src="${esc(src)}" alt="Repair photo for ${esc(t.wo_number)}"><span class="hint">🔍 Click to zoom</span></button>
    <div style="display:flex;flex-direction:column;gap:12px">
      <div class="row" style="gap:8px"><span class="mono white" style="font-size:1.1rem">${esc(t.wo_number)}</span>${badge(t.priority)}</div>
      <div><div class="mono cyan">${esc(t.transformer_id)} · <span style="font-family:inherit;color:var(--text)">${esc(t.transformer?.village)}</span></div>
        <div class="small muted">Lineman: ${esc(t.lineman?.name)} · photo at ${fmtTime(t.updated_at)}</div></div>
      <div><div class="label-small">Likely fault</div><div class="amber">${esc(t.likely_fault)}</div></div>
      <div><div class="label-small">Tools / spares required</div><div class="small" style="color:#cbd5e1">${t.tools_and_spares.map(esc).join(' · ')}</div></div>
      ${ai ? `<div class="ai-box">
        <div class="spread tiny dim"><span>AI pre-check (suggestion only)</span><span>${esc(ai.model)}</span></div>
        <div class="row" style="margin-top:4px;gap:8px"><span class="${AI_TONE[ai.label] || ''}" style="font-weight:500">${esc(ai.label)}</span>
          <div class="conf"><div style="width:${ai.confidence * 100}%"></div></div><span class="mono small">${Math.round(ai.confidence * 100)}%</span></div>
      </div>` : ''}
      <textarea class="input" rows="2" maxlength="500" placeholder="Note to lineman (sent on Reject / Escalate)"></textarea>
      <div class="actions-3" style="margin-top:auto">
        <button class="btn btn-green" data-d="approve">✓ Approve</button>
        <button class="btn btn-red" data-d="reject">✕ Reject</button>
        <button class="btn btn-amber" data-d="escalate">⇪ Escalate</button>
      </div>
    </div>`
  el.querySelector('.photo-btn').onclick = () => lightbox(src)
  el.querySelectorAll('[data-d]').forEach((btn) => {
    btn.onclick = async () => {
      const decision = btn.dataset.d
      const buttons = el.querySelectorAll('[data-d]')
      buttons.forEach((b) => (b.disabled = true))
      try {
        const r = await api.review(t.id, decision, el.querySelector('textarea').value.trim())
        toast(`${t.wo_number}: ${{ approve: "approved", reject: "rejected", escalate: "escalated" }[decision]}${r.telegram_sent ? ' · lineman notified on Telegram' : ''}`, decision === 'approve' ? 'ok' : 'warn')
        el.remove()
        cards.delete(t.id)
        refresh()
      } catch (e) {
        toast(e.message, 'error')
        if (e.status === 401) { setPin(null); showLogin() }
        buttons.forEach((b) => (b.disabled = false))
      }
    }
  })
  return el
}

async function refresh() {
  const [pending, waiting] = await Promise.all([api.tickets('pending_review'), api.tickets('assigned,awaiting_photo,retake')])

  // Pending review: add new cards, remove finished ones, keep the rest untouched.
  const box = $('#pending')
  const ids = new Set(pending.map((t) => t.id))
  for (const [id, el] of cards) if (!ids.has(id)) { el.remove(); cards.delete(id) }
  pending.forEach((t) => {
    if (!cards.has(t.id)) {
      const el = reviewCard(t)
      cards.set(t.id, el)
      box.append(el)
    }
  })
  $('#pending-loading')?.remove()
  const empty = $('#pending-empty')
  if (pending.length) empty?.remove()
  else if (!empty) box.insertAdjacentHTML('beforeend', '<div class="empty" id="pending-empty">No photos waiting for review. When a lineman sends a photo to the bot it appears here within a few seconds.</div>')

  // Waiting for photo: re-render only when something changed (keeps file pickers stable).
  const sig = JSON.stringify(waiting.map((t) => [t.id, t.status, t.reviewer_note]))
  if (sig !== waitingSig) {
    waitingSig = sig
    $('#waiting-card').classList.toggle('hidden', !waiting.length)
    const list = $('#waiting')
    list.innerHTML = ''
    waiting.forEach((t) => {
      const row = document.createElement('div')
      row.className = 'row small'
      row.style.cssText = 'padding:8px 0;border-top:1px solid rgba(30,58,95,.5)'
      row.innerHTML = `<span class="mono">${esc(t.wo_number)}</span><span class="mono cyan">${esc(t.transformer_id)}</span>
        <span class="muted">${esc(t.transformer?.village)} · ${esc(t.lineman?.name)}</span>${badge(t.status)}
        ${t.reviewer_note ? `<span class="tiny orange">"${esc(t.reviewer_note)}"</span>` : ''}<span style="margin-left:auto"></span>`
      row.lastElementChild.append(simulatePhotoButton(t.id, refresh))
      list.append(row)
    })
  }
}

getPin() ? showQueue() : showLogin()
