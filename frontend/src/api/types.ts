export type Role = 'owner' | 'approver' | 'editor' | 'viewer'
export type EntityKind = 'personal' | 'family' | 'company'
export const ACCOUNT_TYPES = [
  'checking',
  'savings',
  'savings_box',
  'wallet',
  'credit_card',
  'investment',
  'cash',
] as const
export type AccountType = (typeof ACCOUNT_TYPES)[number]

export interface MeEntity {
  id: string
  name: string
  kind: EntityKind
  role: Role
  default_currency: string
}

export interface Me {
  id: string
  email: string
  display_name: string
  locale: string
  totp_enabled: boolean
  passkeys: number
  entities: MeEntity[]
}

export interface Account {
  id: string
  entity_id: string
  name: string
  type: AccountType
  currency: string
  opening_balance_cents: number
  opening_balance_date: string | null
  institution: string | null
  archived: boolean
}

export interface AccountInput {
  name: string
  type: AccountType
  currency: string
  opening_balance_cents: number
  opening_balance_date: string | null
  institution: string | null
}

export interface Invitation {
  email: string
  display_name: string | null
  entity_name: string | null
  role: Role | null
  existing_user: boolean
}

const RANK: Record<Role, number> = { viewer: 1, editor: 2, approver: 3, owner: 4 }
export const hasRole = (role: Role, minimum: Role): boolean => RANK[role] >= RANK[minimum]
