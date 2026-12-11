import i18n from './index'

test('pt-BR is the default and ICU plurals work', async () => {
  expect(i18n.language).toBe('pt-BR')
  expect(i18n.t('format.accountCount', { count: 0 })).toBe('Nenhuma conta')
  expect(i18n.t('format.accountCount', { count: 1 })).toBe('1 conta')
  expect(i18n.t('format.accountCount', { count: 3 })).toBe('3 contas')
  await i18n.changeLanguage('en')
  expect(i18n.t('format.accountCount', { count: 3 })).toBe('3 accounts')
  await i18n.changeLanguage('pt-BR')
})
