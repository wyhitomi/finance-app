import { formatDate, formatDateTime, formatMoney, parseMoneyToCents, todayIso } from './format'

const nbsp = new RegExp(String.fromCharCode(0xa0), 'g')

test('formats cents as BRL in pt-BR', () => {
  expect(formatMoney(123456).replace(nbsp, ' ')).toBe('R$ 1.234,56')
  expect(formatMoney(-5).replace(nbsp, ' ')).toBe('-R$ 0,05')
})

test('formats other currencies and locales', () => {
  expect(formatMoney(100050, 'USD', 'en')).toBe('$1,000.50')
})

test('parses money input into integer cents', () => {
  expect(parseMoneyToCents('1.234,56')).toBe(123456)
  expect(parseMoneyToCents('R$ 10')).toBe(1000)
  expect(parseMoneyToCents('-0,5')).toBe(-50)
  expect(parseMoneyToCents('1,234.56', 'en')).toBe(123456)
  expect(parseMoneyToCents('abc')).toBeNull()
  expect(parseMoneyToCents('1,234')).toBeNull()
})

test('business dates never shift with the time zone', () => {
  expect(formatDate('2026-01-01')).toBe('01/01/2026')
  expect(formatDate('2026-12-31', 'en')).toBe('12/31/26')
})

test('timestamps use America/Sao_Paulo', () => {
  // 02:30 UTC is still the previous day (23:30) in São Paulo (UTC-3).
  expect(formatDateTime('2026-03-01T02:30:00Z')).toBe('28/02/2026, 23:30')
  expect(todayIso(new Date('2026-03-01T02:30:00Z'))).toBe('2026-02-28')
})
