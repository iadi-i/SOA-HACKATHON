import { $, api, esc, fmtTime, initShell, onStats, poll, toast } from './common.js'

initShell('linemen.html')

onStats((s) => {
  const name = s.telegram?.bot_username
  $('#bot-name').innerHTML = name ? `<a href="https://t.me/${esc(name)}" target="_blank" rel="noopener">@${esc(name)}</a>` : 'the bot'
  $('#no-bot').classList.toggle('hidden', !!name)
})

let lastSig = ''
let linemen = []

function card(l) {
  const others = linemen.filter((o) => o.id !== l.id)
  // Someone who is not linked but still holds open work orders (e.g. he left the job): offer to move them.
  const reassign = !l.linked && l.open_tickets > 0 && others.length ? `
      <div class="warn-box row" style="margin-top:10px;gap:8px">
        <span>⚠ ${l.open_tickets} open work order(s) still with ${esc(l.name.split(' ')[0])}.</span>
        <span style="margin-left:auto" class="row">
          <select class="input" data-to="${l.id}" style="width:auto;padding:6px 10px">
            ${others.map((o) => `<option value="${o.id}">${esc(o.name)}${o.linked ? '' : ' (not linked)'}</option>`).join('')}
          </select>
          <button class="btn btn-amber" data-reassign="${l.id}">Reassign</button>
        </span>
      </div>` : ''
  return `
    <div class="card">
      <div class="row" style="gap:16px">
        <div class="avatar" style="width:48px;height:48px;font-size:1rem">${esc(l.name.split(' ').map((p) => p[0]).join(''))}</div>
        <div style="flex:1">
          <div class="white" style="font-weight:500">${esc(l.name)} <span class="mono tiny dim">ID ${l.id}</span></div>
          <div class="small muted">Base: ${esc(l.base_village)} · Language: ${{ odia: 'Odia (ଓଡ଼ିଆ)', hindi: 'Hindi (हिन्दी)', english: 'English' }[l.language] || esc(l.language)}${l.lang_chosen ? ' <span class="tiny dim">(chosen in Telegram)</span>' : ''} · ${l.open_tickets} open ticket(s)</div>
        </div>
        <div style="text-align:right">${l.linked
          ? `<span class="badge b-green" style="padding:4px 12px">✓ Linked to Telegram</span>
             <div class="tiny dim" style="margin-top:4px">since ${fmtTime(l.linked_at)}</div>
             <button class="btn btn-ghost" data-unlink="${l.id}" style="margin-top:8px;padding:5px 12px;font-size:.8rem">Unlink</button>`
          : `<span class="badge b-amber" style="padding:4px 12px">Not linked</span><div class="mono tiny dim" style="margin-top:4px">send: /start ${l.id}</div>`}</div>
      </div>${reassign}
    </div>`
}

async function refresh(force = false) {
  linemen = await api.linemen()
  const sig = JSON.stringify(linemen.map((l) => [l.id, l.linked, l.linked_at, l.open_tickets]))
  if (!force && sig === lastSig) return   // keep an open dropdown intact between polls
  lastSig = sig
  $('#linemen').innerHTML = linemen.map(card).join('')
}

$('#linemen').addEventListener('click', async (e) => {
  const un = e.target.closest('[data-unlink]')
  const re = e.target.closest('[data-reassign]')
  if (!un && !re) return
  const btn = un || re
  try {
    if (un) {
      const l = linemen.find((x) => x.id === Number(un.dataset.unlink))
      if (!confirm(`Unlink ${l.name} from Telegram?\n\nHe will get a message, stop receiving work orders, and new faults will go to linked linemen. He can rejoin any time with /start.`)) return
      btn.disabled = true
      const r = await api.unlinkLineman(l.id)
      toast(`${r.name} unlinked${r.open_tickets ? ` · ${r.open_tickets} open work order(s) need a new lineman` : ''}`, r.open_tickets ? 'warn' : 'ok')
    } else {
      const from = Number(re.dataset.reassign)
      const to = Number($(`[data-to="${from}"]`).value)
      btn.disabled = true
      const r = await api.reassignLineman(from, to)
      toast(`${r.moved} work order(s) moved to ${linemen.find((x) => x.id === to)?.name}`, 'ok')
    }
    refresh(true)
  } catch (err) {
    toast(err.message, 'error')
    btn.disabled = false
  }
})

poll(refresh)
