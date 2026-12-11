import { type FormEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { ACCOUNT_TYPES, type AccountInput, type AccountType } from '../api/types'
import { parseMoneyToCents, todayIso } from '../i18n/format'

interface Props {
  defaultCurrency: string
  onSubmit: (input: AccountInput) => Promise<unknown>
  onCancel: () => void
}

export function AccountForm({ defaultCurrency, onSubmit, onCancel }: Props) {
  const { t, i18n } = useTranslation()
  const [name, setName] = useState('')
  const [type, setType] = useState<AccountType>('checking')
  const [balance, setBalance] = useState('0,00')
  const [balanceDate, setBalanceDate] = useState(todayIso())
  const [institution, setInstitution] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    const cents = parseMoneyToCents(balance, i18n.language)
    if (cents === null) {
      setError(t('accounts.form.invalidAmount'))
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onSubmit({
        name: name.trim(),
        type,
        currency: defaultCurrency,
        opening_balance_cents: cents,
        opening_balance_date: balanceDate || null,
        institution: institution.trim() || null,
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : t('errors.unknown'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card form" onSubmit={submit} aria-labelledby="account-form-title">
      <h2 id="account-form-title">{t('accounts.form.title')}</h2>
      <label>
        {t('accounts.form.name')}
        <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} />
      </label>
      <label>
        {t('accounts.form.type')}
        <select value={type} onChange={(e) => setType(e.target.value as AccountType)}>
          {ACCOUNT_TYPES.map((value) => (
            <option key={value} value={value}>
              {t(`accounts.type.${value}`)}
            </option>
          ))}
        </select>
      </label>
      <div className="row">
        <label>
          {t('accounts.form.openingBalance')}
          <input
            value={balance}
            onChange={(e) => setBalance(e.target.value)}
            inputMode="decimal"
            required
          />
        </label>
        <label>
          {t('accounts.form.openingBalanceDate')}
          <input type="date" value={balanceDate} onChange={(e) => setBalanceDate(e.target.value)} />
        </label>
      </div>
      <label>
        {t('accounts.form.institution')}
        <input
          value={institution}
          onChange={(e) => setInstitution(e.target.value)}
          maxLength={200}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="button" className="secondary" onClick={onCancel}>
          {t('common.cancel')}
        </button>
        <button type="submit" disabled={busy}>
          {busy ? t('common.saving') : t('common.save')}
        </button>
      </div>
    </form>
  )
}
