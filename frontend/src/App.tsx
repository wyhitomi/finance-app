import { type QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { RouterProvider, createBrowserRouter } from 'react-router'

import { useMe } from './api/hooks'
import { makeQueryClient } from './api/queryClient'
import { AppShell } from './components/AppShell'
import { InvitePage } from './pages/InvitePage'
import { LoginPage } from './pages/LoginPage'

function Home() {
  const { t } = useTranslation()
  const me = useMe()
  if (me.isPending) return <p className="center muted">{t('common.loading')}</p>
  if (me.isError) {
    return (
      <p className="center error" role="alert">
        {me.error.message}
      </p>
    )
  }
  return me.data ? <AppShell me={me.data} /> : <LoginPage />
}

const router = createBrowserRouter([
  { path: '/', element: <Home /> },
  { path: '/invite/:token', element: <InvitePage /> },
  { path: '*', element: <Home /> },
])

export default function App({ queryClient = makeQueryClient() }: { queryClient?: QueryClient }) {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
}
