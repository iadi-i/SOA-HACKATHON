// Admin login page. Holds no secrets: the email and password go only to our own backend
// (POST /api/admin/login), which checks them and sets an HttpOnly session cookie.
const $ = (s) => document.querySelector(s)
const form = $('#login-form')
const errBox = $('#error')

// Already signed in as an admin? Go straight to the dashboard.
fetch('/api/admin/me', { credentials: 'same-origin', cache: 'no-store' })
  .then((r) => { if (r.ok) location.replace('/admin/dashboard') })
  .catch(() => {})

$('#pw-toggle').addEventListener('click', (e) => {
  const pw = $('#password')
  const show = pw.type === 'password'
  pw.type = show ? 'text' : 'password'
  e.currentTarget.textContent = show ? 'Hide' : 'Show'
  e.currentTarget.setAttribute('aria-pressed', String(show))
  e.currentTarget.setAttribute('aria-label', show ? 'Hide password' : 'Show password')
  pw.focus()
})

function showError(text, tone = 'error') {
  errBox.textContent = text
  errBox.classList.toggle('warn', tone === 'warn')
  errBox.classList.remove('hidden')
  form.classList.remove('shake'); void form.offsetWidth; form.classList.add('shake')
}

function busy(on) {
  $('#submit').disabled = on
  $('#spinner').classList.toggle('hidden', !on)
  $('#submit-text').textContent = on ? 'Verifying credentials…' : 'Sign in securely'
}

form.addEventListener('submit', async (e) => {
  e.preventDefault()
  errBox.classList.add('hidden')
  const email = $('#email').value.trim()
  const password = $('#password').value
  if (!email || !password) return showError('Enter your admin email and password.')
  if (!$('#email').checkValidity()) return showError('Enter a valid email address.')

  busy(true)
  try {
    const res = await fetch('/api/admin/login', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    const data = await res.json().catch(() => ({}))
    if (res.ok) {
      $('#password').value = ''
      $('#submit-text').textContent = 'Access granted · opening dashboard…'
      location.replace(data.redirect || '/admin/dashboard')
      return
    }
    $('#password').value = ''
    const msg = typeof data.detail === 'string' ? data.detail : ''
    if (res.status === 401) showError('Invalid email or password.')
    else if (res.status === 403) showError(msg || 'This account is not authorized for admin access.')
    else if (res.status === 429) showError(msg || 'Too many failed attempts. Please wait and try again.', 'warn')
    else showError(msg || `Sign-in failed (${res.status}). Try again shortly.`)
  } catch {
    showError('Cannot reach the server. Check your connection and try again.')
  } finally {
    if (!$('#submit-text').textContent.startsWith('Access granted')) busy(false)
  }
})
