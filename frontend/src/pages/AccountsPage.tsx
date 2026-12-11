import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useAccounts, useCreateAccount } from '../api/hooks'
import { type MeEntity, hasRole } from '../api/types'
import { AccountForm } from '../components/AccountForm'
import { formatDate, formatMoney } from '../i18n/format'

export function AccountsPage({ entity }: { entity: MeEntity }) {
  const { t, i18n } = useTranslation()
  const accounts = useAccounts(entity.id)
  const create = useCreateAccount(entity.id)
  const [showForm, setShowForm] = useState(false)
  const canCreate = hasRole(entity.role, 'approver')
  const locale = i18n.language

  const totals = new Map<string, number>()
  for (const account of accounts.data ?? []) {
    totals.set(
      account.currency,
      (totals.get(account.currency) ?? 0) + account.opening_balance_cents,
    )
  }

  return (
    <section aria-labelledby="accounts-title">
      <div className="section-header">
        <div>
          <h1 id="accounts-title">{t('accounts.title')}</h1>
          <p className="muted">
            {t('format.accountCount', { count: accounts.data?.length ?? 0 })} ·{' '}
            {t(`roles.${entity.role}`)}
          </p>
        </div>
        {canCreate && !showForm && (
          <button onClick={() => setShowForm(true)}>{t('accounts.new')}</button>
        )}
      </div>

      {showForm && (
        <AccountForm
          defaultCurrency={entity.default_currency}
          onCancel={() => setShowForm(false)}
          onSubmit={async (input) => {
            await create.mutateAsync(input)
            setShowForm(false)
          }}
        />
      )}

      {accounts.isPending && <p className="muted">{t('common.loading')}</p>}
      {accounts.isError && (
        <p className="error" role="alert">
          {accounts.error.message}
        </p>
      )}
      {accounts.data?.length === 0 && (
        <div className="card empty">
          <p>{t('accounts.empty')}</p>
          {!canCreate && <p className="muted">{t('accounts.emptyReadOnly')}</p>}
        </div>
      )}

      <ul className="account-list">
        {accounts.data?.map((account) => (
          <li key={account.id} className="card account">
            <div>
              <strong>{account.name}</strong>
              <span className="muted">
                {t(`accounts.type.${account.type}`)}
                {account.institution ? ` · ${account.institution}` : ''}
              </span>
            </div>
            <div className="amount">
              <span className={account.opening_balance_cents < 0 ? 'negative' : undefined}>
                {formatMoney(account.opening_balance_cents, account.currency, locale)}
              </span>
              {account.opening_balance_date && (
                <span className="muted small">
                  {t('accounts.openingOn', {
                    date: formatDate(account.opening_balance_date, locale),
                  })}
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>

      {totals.size > 0 && (
        <div className="card total">
          <span>{t('accounts.totalOpening')}</span>
          <span>
            {[...totals.entries()]
              .map(([currency, cents]) => formatMoney(cents, currency, locale))
              .join(' · ')}
          </span>
        </div>
      )}
    </section>
  )
}
