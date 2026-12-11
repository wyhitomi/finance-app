/** Locale-aware formatting with Intl. Money is always integer cents + ISO currency. */

export const TIME_ZONE = 'America/Sao_Paulo'

export function formatMoney(cents: number, currency = 'BRL', locale = 'pt-BR'): string {
  return new Intl.NumberFormat(locale, { style: 'currency', currency }).format(cents / 100)
}

/** Parses user input like "1.234,56" (pt-BR) or "1,234.56" (en) into integer cents. */
export function parseMoneyToCents(input: string, locale = 'pt-BR'): number | null {
  const parts = new Intl.NumberFormat(locale).formatToParts(12345.6)
  const group = parts.find((p) => p.type === 'group')?.value ?? '.'
  const decimal = parts.find((p) => p.type === 'decimal')?.value ?? ','
  const cleaned = input
    .trim()
    .replace(/[^\d,.\-−]/g, '')
    .replace(/−/g, '-')
    .split(group)
    .join('')
    .replace(decimal, '.')
  if (!/^-?\d+(\.\d{0,2})?$/.test(cleaned)) return null
  const [whole, fraction = ''] = cleaned.replace('-', '').split('.')
  const cents = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  return cleaned.startsWith('-') ? -cents : cents
}

/** Business dates (cash/accrual) are plain `YYYY-MM-DD` with no time: never shift them. */
export function formatDate(isoDate: string, locale = 'pt-BR'): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  return new Intl.DateTimeFormat(locale, { timeZone: 'UTC', dateStyle: 'short' }).format(
    new Date(Date.UTC(y, m - 1, d)),
  )
}

/** Instants (timestamps) are shown in the business time zone. */
export function formatDateTime(isoInstant: string, locale = 'pt-BR'): string {
  return new Intl.DateTimeFormat(locale, {
    timeZone: TIME_ZONE,
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(new Date(isoInstant))
}

/** Today's date in the business time zone, as YYYY-MM-DD. */
export function todayIso(now = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: TIME_ZONE }).format(now)
}
