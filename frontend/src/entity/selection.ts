import type { MeEntity } from '../api/types'

const KEY = 'finapp.entity'

/** Picks the remembered entity if it is still visible, else the first visible one. */
export function pickEntity(entities: MeEntity[], remembered: string | null): MeEntity | undefined {
  return entities.find((e) => e.id === remembered) ?? entities[0]
}

export const rememberedEntity = (): string | null => globalThis.localStorage?.getItem(KEY) ?? null
export const rememberEntity = (id: string): void => globalThis.localStorage?.setItem(KEY, id)
