import { QueryCache, QueryClient } from '@tanstack/react-query'

import { ApiError } from './client'

export function makeQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      // Session expired or revoked: drop to the login screen.
      onError: (error) => {
        if (error instanceof ApiError && error.status === 401) signedOut(client)
      },
    }),
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 1,
      },
    },
  })
  return client
}

/** Forget every cached (financial) query and mark the user as signed out. */
export function signedOut(client: QueryClient): void {
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' })
  client.setQueryData(['me'], null)
}
