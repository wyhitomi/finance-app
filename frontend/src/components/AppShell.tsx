import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { useLogout } from '../api/hooks'
import type { Me } from '../api/types'
import { pickEntity, rememberEntity, rememberedEntity } from '../entity/selection'
import { type Locale, SUPPORTED_LOCALES, setLocale } from '../i18n'
import { AccountsPage } from '../pages/AccountsPage'
import { EntitySwitcher } from './EntitySwitcher'

export function AppShell({ me }: { me: Me }) {
  const { t, i18n } = useTranslation()
  const logout = useLogout()
  const [selected, setSelected] = useState(() => pickEntity(me.entities, rememberedEntity())?.id)
  const entity = me.entities.find((e) => e.id === selected)

  return (
    <div className="shell">
      <header className="topbar">
        <EntitySwitcher
          entities={me.entities}
          selectedId={selected}
          onSelect={(id) => {
            rememberEntity(id)
            setSelected(id)
          }}
        />
        <div className="topbar-actions">
          <select
            aria-label={t('common.language')}
            value={i18n.language}
            onChange={(e) => void setLocale(e.target.value as Locale)}
          >
            {SUPPORTED_LOCALES.map((locale) => (
              <option key={locale} value={locale}>
                {t(`languages.${locale}`)}
              </option>
            ))}
          </select>
          <button className="secondary" onClick={() => logout.mutate()}>
            {t('common.logout')}
          </button>
        </div>
      </header>
      <main className="content">
        <p className="muted small">{t('shell.greeting', { name: me.display_name })}</p>
        {entity ? (
          <AccountsPage key={entity.id} entity={entity} />
        ) : (
          <div className="card empty">
            <p>{t('entity.none')}</p>
          </div>
        )}
      </main>
    </div>
  )
}
