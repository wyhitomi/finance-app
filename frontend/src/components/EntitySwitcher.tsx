import { useTranslation } from 'react-i18next'

import type { MeEntity } from '../api/types'

interface Props {
  entities: MeEntity[]
  selectedId: string | undefined
  onSelect: (id: string) => void
}

/** Lists only the entities the API returned for this user (memberships). */
export function EntitySwitcher({ entities, selectedId, onSelect }: Props) {
  const { t } = useTranslation()
  if (entities.length === 0) return null
  return (
    <label className="entity-switcher">
      <span className="visually-hidden">{t('entity.switcherLabel')}</span>
      <select value={selectedId} onChange={(e) => onSelect(e.target.value)}>
        {(['personal', 'family', 'company'] as const).map((kind) => {
          const group = entities.filter((e) => e.kind === kind)
          if (group.length === 0) return null
          return (
            <optgroup key={kind} label={t(`entity.kind.${kind}`)}>
              {group.map((entity) => (
                <option key={entity.id} value={entity.id}>
                  {entity.name}
                </option>
              ))}
            </optgroup>
          )
        })}
      </select>
    </label>
  )
}
