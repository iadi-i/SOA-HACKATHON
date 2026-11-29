import { $, api, esc, fmtTime, initShell, onStats, poll } from './common.js'

initShell('linemen.html')

onStats((s) => {
  const name = s.telegram?.bot_username
  $('#bot-name').innerHTML = name ? `<a href="https://t.me/${esc(name)}" target="_blank" rel="noopener">@${esc(name)}</a>` : 'the bot'
  $('#no-bot').classList.toggle('hidden', !!name)
})

poll(async () => {
  const list = await api.linemen()
  $('#linemen').innerHTML = list.map((l) => `
    <div class="card row" style="gap:16px">
      <div class="avatar" style="width:48px;height:48px;background:var(--line);color:var(--cyan);font-weight:600">${esc(l.name.split(' ').map((p) => p[0]).join(''))}</div>
      <div style="flex:1">
        <div class="white" style="font-weight:500">${esc(l.name)} <span class="mono tiny dim">ID ${l.id}</span></div>
        <div class="small muted">Base: ${esc(l.base_village)} · Language: ${l.language === 'odia' ? 'Odia (ଓଡ଼ିଆ)' : 'Hindi (हिन्दी)'} · ${l.open_tickets} open ticket(s)</div>
      </div>
      <div style="text-align:right">${l.linked
        ? `<span class="badge b-green" style="padding:4px 12px">✓ Linked to Telegram</span><div class="tiny dim" style="margin-top:4px">since ${fmtTime(l.linked_at)}</div>`
        : `<span class="badge b-amber" style="padding:4px 12px">Not linked</span><div class="mono tiny dim" style="margin-top:4px">send: /start ${l.id}</div>`}</div>
    </div>`).join('')
})
