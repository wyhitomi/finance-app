import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'

import type { MeEntity } from '../api/types'
import { pickEntity } from '../entity/selection'
import { EntitySwitcher } from './EntitySwitcher'

const entities: MeEntity[] = [
  { id: 'p1', name: 'PF Ana', kind: 'personal', role: 'owner', default_currency: 'BRL' },
  { id: 'f1', name: 'Família', kind: 'family', role: 'editor', default_currency: 'BRL' },
  { id: 'c1', name: 'Empresa X', kind: 'company', role: 'viewer', default_currency: 'BRL' },
]

test('shows only the entities returned by the API, grouped by kind', () => {
  render(<EntitySwitcher entities={entities} selectedId="p1" onSelect={() => {}} />)
  const options = screen.getAllByRole('option').map((o) => o.textContent)
  expect(options).toEqual(['PF Ana', 'Família', 'Empresa X'])
  expect(screen.getAllByRole('group').map((g) => g.getAttribute('label'))).toEqual([
    'Pessoal',
    'Família',
    'Empresas',
  ])
})

test('selecting an entity calls back with its id', async () => {
  const onSelect = vi.fn()
  render(<EntitySwitcher entities={entities} selectedId="p1" onSelect={onSelect} />)
  await userEvent.selectOptions(screen.getByRole('combobox'), 'c1')
  expect(onSelect).toHaveBeenCalledWith('c1')
})

test('a remembered entity that is no longer visible is ignored', () => {
  expect(pickEntity(entities, 'gone')?.id).toBe('p1')
  expect(pickEntity(entities, 'c1')?.id).toBe('c1')
  expect(pickEntity([], 'c1')).toBeUndefined()
})
