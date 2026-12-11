import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import type { MeEntity } from '../api/types'
import { mockApi, renderWithClient } from '../test/utils'
import { AccountsPage } from './AccountsPage'

const entity = (role: MeEntity['role']): MeEntity => ({
  id: 'e1',
  name: 'Família',
  kind: 'family',
  role,
  default_currency: 'BRL',
})

const accounts = [
  {
    id: 'a1',
    entity_id: 'e1',
    name: 'Caixinha compartilhada',
    type: 'savings_box',
    currency: 'BRL',
    opening_balance_cents: 150075,
    opening_balance_date: '2026-01-01',
    institution: 'Banco Exemplo',
    archived: false,
  },
]

test('lists accounts with pt-BR money and dates', async () => {
  mockApi({ 'GET /api/entities/e1/accounts': [200, accounts] })
  renderWithClient(<AccountsPage entity={entity('viewer')} />)
  expect(await screen.findByText('Caixinha compartilhada')).toBeInTheDocument()
  expect(screen.getAllByText(/R\$\s1\.500,75/)).toHaveLength(2) // row + total
  expect(screen.getByText('saldo inicial em 01/01/2026')).toBeInTheDocument()
  expect(screen.getByText('Caixinha · Banco Exemplo')).toBeInTheDocument()
  expect(screen.getByText(/1 conta/)).toBeInTheDocument()
})

test('viewers cannot create accounts', async () => {
  mockApi({ 'GET /api/entities/e1/accounts': [200, []] })
  renderWithClient(<AccountsPage entity={entity('viewer')} />)
  expect(await screen.findByText('Nenhuma conta cadastrada ainda.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Nova conta' })).not.toBeInTheDocument()
})

test('approvers create an account, amount converted to cents', async () => {
  const fetchMock = mockApi({
    'GET /api/entities/e1/accounts': [200, []],
    'POST /api/entities/e1/accounts': [201, accounts[0]],
  })
  renderWithClient(<AccountsPage entity={entity('approver')} />)
  await userEvent.click(await screen.findByRole('button', { name: 'Nova conta' }))
  await userEvent.type(screen.getByLabelText('Nome'), 'Conta Nova')
  const balance = screen.getByLabelText('Saldo inicial')
  await userEvent.clear(balance)
  await userEvent.type(balance, '1.234,56')
  await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))

  const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')
  expect(post).toBeDefined()
  const body = JSON.parse(String(post?.[1]?.body))
  expect(body).toMatchObject({ name: 'Conta Nova', opening_balance_cents: 123456, currency: 'BRL' })
})

test('invalid amounts are rejected before calling the API', async () => {
  const fetchMock = mockApi({ 'GET /api/entities/e1/accounts': [200, []] })
  renderWithClient(<AccountsPage entity={entity('owner')} />)
  await userEvent.click(await screen.findByRole('button', { name: 'Nova conta' }))
  await userEvent.type(screen.getByLabelText('Nome'), 'X')
  const balance = screen.getByLabelText('Saldo inicial')
  await userEvent.clear(balance)
  await userEvent.type(balance, 'abc')
  await userEvent.click(screen.getByRole('button', { name: 'Salvar' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Valor inválido')
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)
})
