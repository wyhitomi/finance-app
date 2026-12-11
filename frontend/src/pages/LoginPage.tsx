import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { loginWithPasskey, loginWithTotp, passkeysSupported } from '../auth/passkey'

export function LoginPage() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [showTotp, setShowTotp] = useState(!passkeysSupported())
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
      await queryClient.invalidateQueries({ queryKey: ['me'] })
    } catch (e) {
      const cancelled = e instanceof Error && e.name === 'NotAllowedError'
      setError(
        cancelled ? t('login.cancelled') : e instanceof Error ? e.message : t('errors.unknown'),
      )
    } finally {
      setBusy(false)
    }
  }

  function submitTotp(event: FormEvent) {
    event.preventDefault()
    void run(() => loginWithTotp(email, code))
  }

  return (
    <main className="auth-page">
      <div className="card auth-card">
        <img src="/icons/icon.svg" alt="" width={56} height={56} />
        <h1>{t('app.name')}</h1>
        <p className="muted">{t('app.tagline')}</p>

        {passkeysSupported() && (
          <button className="primary-lg" disabled={busy} onClick={() => void run(loginWithPasskey)}>
            {busy ? t('login.waiting') : t('login.passkey')}
          </button>
        )}

        {showTotp ? (
          <form className="form" onSubmit={submitTotp}>
            <label>
              {t('login.email')}
              <input
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>
            <label>
              {t('login.code')}
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                required
              />
            </label>
            <button type="submit" className="secondary" disabled={busy}>
              {t('login.totpSubmit')}
            </button>
          </form>
        ) : (
          <button className="link" onClick={() => setShowTotp(true)}>
            {t('login.useTotp')}
          </button>
        )}

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <p className="muted small">{t('login.inviteOnly')}</p>
      </div>
    </main>
  )
}
