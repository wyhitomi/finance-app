import { render, screen } from '@testing-library/react'

import App from './App'
import { mockApi } from './test/utils'

test('unauthenticated visitors see the passkey login', async () => {
  mockApi({ 'GET /api/auth/me': [401, { error: { code: 'auth.not_authenticated' } }] })
  Object.defineProperty(window, 'PublicKeyCredential', {
    value: function () {},
    configurable: true,
  })
  render(<App />)
  expect(await screen.findByRole('button', { name: 'Entrar com passkey' })).toBeInTheDocument()
  expect(screen.getByText('O acesso é somente por convite.')).toBeInTheDocument()
})

test('signed-in users see their entities and accounts', async () => {
  mockApi({
    'GET /api/auth/me': [
      200,
      {
        id: 'u1',
        email: 'ana@example.test',
        display_name: 'Ana',
        locale: 'pt-BR',
        totp_enabled: false,
        passkeys: 1,
        entities: [
          { id: 'e1', name: 'PF Ana', kind: 'personal', role: 'owner', default_currency: 'BRL' },
        ],
      },
    ],
    'GET /api/entities/e1/accounts': [200, []],
  })
  render(<App />)
  expect(await screen.findByText('Olá, Ana')).toBeInTheDocument()
  expect(screen.getByRole('option', { name: 'PF Ana' })).toBeInTheDocument()
  expect(await screen.findByRole('heading', { name: 'Contas' })).toBeInTheDocument()
})

test('signing out returns to the login screen', async () => {
  const fetchMock = mockApi({
    'GET /api/auth/me': [
      200,
      {
        id: 'u1',
        email: 'ana@example.test',
        display_name: 'Ana',
        locale: 'pt-BR',
        totp_enabled: false,
        passkeys: 1,
        entities: [],
      },
    ],
    'POST /api/auth/logout': [200, { ok: true }],
  })
  Object.defineProperty(window, 'PublicKeyCredential', {
    value: function () {},
    configurable: true,
  })
  render(<App />)
  ;(await screen.findByRole('button', { name: 'Sair' })).click()
  expect(await screen.findByRole('button', { name: 'Entrar com passkey' })).toBeInTheDocument()
  expect(fetchMock.mock.calls.some(([url]) => String(url) === '/api/auth/logout')).toBe(true)
})
