import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api, post } from './client'
import type { Account, AccountInput, Me } from './types'

export function useMe() {
  return useQuery<Me | null>({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await api<Me>('/api/auth/me')
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: 60_000,
  })
}

export function useAccounts(entityId: string | undefined) {
  return useQuery<Account[]>({
    queryKey: ['accounts', entityId],
    queryFn: () => api<Account[]>(`/api/entities/${entityId}/accounts`),
    enabled: Boolean(entityId),
  })
}

export function useCreateAccount(entityId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: AccountInput) => post<Account>(`/api/entities/${entityId}/accounts`, input),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['accounts', entityId] }),
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => post('/api/auth/logout'),
    onSuccess: () => {
      queryClient.clear()
      queryClient.setQueryData(['me'], null)
    },
  })
}
