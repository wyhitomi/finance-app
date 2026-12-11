import { ACCOUNT_TYPES } from '../api/types'
import i18n from './index'

// Keys built dynamically (t(`roles.${role}`)) are invisible to scripts/check-i18n.mjs,
// so every enum value is checked here.
const dynamicKeys = [
  ...ACCOUNT_TYPES.map((t) => `accounts.type.${t}`),
  ...['owner', 'approver', 'editor', 'viewer'].map((r) => `roles.${r}`),
  ...['personal', 'family', 'company'].map((k) => `entity.kind.${k}`),
  'languages.pt-BR',
  'languages.en',
]

test.each(dynamicKeys)('pt-BR has %s', (key) => {
  expect(i18n.exists(key, { lng: 'pt-BR', fallbackLng: false })).toBe(true)
})
