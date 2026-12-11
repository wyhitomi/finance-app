import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router'

import { api } from '../api/client'
import type { Invitation } from '../api/types'
import { guessDeviceName, registerPasskeyFromInvitation } from '../auth/passkey'

export function InvitePage() {
  const { token = '' } = useParams()
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const invitation = useQuery({
    queryKey: ['invitation', token],
    queryFn: () => api<Invitation>(`/api/auth/invitations/${encodeURIComponent(token)}`),
    retry: false,
  })
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await registerPasskeyFromInvitation(token, name.trim() || null, guessDeviceName())
      await queryClient.invalidateQueries({ queryKey: ['me'] })
      await navigate('/', { replace: true })
    } catch (e) {
      const cancelled = e instanceof Error && e.name === 'NotAllowedError'
      setError(
        cancelled ? t('login.cancelled') : e instanceof Error ? e.message : t('errors.unknown'),
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-page">
      <div className="card auth-card">
        <h1>{t('invite.title')}</h1>
        {invitation.isPending && <p className="muted">{t('common.loading')}</p>}
        {invitation.isError && (
          <p className="error" role="alert">
            {invitation.error.message}
          </p>
        )}
        {invitation.data && (
          <form className="form" onSubmit={submit}>
            <p>
              {invitation.data.entity_name
                ? t('invite.toEntity', {
                    entity: invitation.data.entity_name,
                    role: t(`roles.${invitation.data.role ?? 'viewer'}`),
                  })
                : t('invite.enroll')}
            </p>
            <p className="muted">{invitation.data.email}</p>
            {!invitation.data.existing_user && (
              <label>
                {t('invite.displayName')}
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="name"
                  required
                  maxLength={200}
                />
              </label>
            )}
            <button type="submit" className="primary-lg" disabled={busy}>
              {busy ? t('login.waiting') : t('invite.createPasskey')}
            </button>
            <p className="muted small">{t('invite.passkeyHelp')}</p>
          </form>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </main>
  )
}
