import i18n from 'i18next'
import ICU from 'i18next-icu'
import { initReactI18next } from 'react-i18next'

import enCommon from '../locales/en/common.json'
import ptBRCommon from '../locales/pt-BR/common.json'

export const DEFAULT_LOCALE = 'pt-BR'
export const SUPPORTED_LOCALES = ['pt-BR', 'en'] as const
export type Locale = (typeof SUPPORTED_LOCALES)[number]

export const resources = {
  'pt-BR': { common: ptBRCommon },
  en: { common: enCommon },
} as const

const STORAGE_KEY = 'finapp.locale'

export function detectLocale(): Locale {
  const stored = globalThis.localStorage?.getItem(STORAGE_KEY)
  if (stored && (SUPPORTED_LOCALES as readonly string[]).includes(stored)) return stored as Locale
  // pt-BR is the product default; English only when explicitly chosen.
  return DEFAULT_LOCALE
}

export async function setLocale(locale: Locale): Promise<void> {
  globalThis.localStorage?.setItem(STORAGE_KEY, locale)
  document.documentElement.lang = locale
  await i18n.changeLanguage(locale)
}

void i18n
  .use(ICU)
  .use(initReactI18next)
  .init({
    resources,
    lng: detectLocale(),
    fallbackLng: DEFAULT_LOCALE,
    defaultNS: 'common',
    ns: ['common'],
    interpolation: { escapeValue: false },
    returnNull: false,
  })

export default i18n
