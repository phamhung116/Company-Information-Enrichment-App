import { useEffect, useMemo, useState } from 'react'
import { Layout } from './components/Layout'
import { LoadingState } from './components/Feedback'
import { api } from './lib/api'
import { navigate } from './lib/navigation'
import { AuthPage } from './pages/AuthPage'
import { CompanyDetailPage } from './pages/CompanyDetailPage'
import { CompanyListPage } from './pages/CompanyListPage'
import { ContactPage } from './pages/ContactPage'
import { CreateCompanyPage } from './pages/CreateCompanyPage'
import { ImportPage } from './pages/ImportPage'
import { SettingsPage } from './pages/SettingsPage'
import type { User } from './types'

type Route =
  | { name: 'companies' }
  | { name: 'create' }
  | { name: 'import' }
  | { name: 'settings' }
  | { name: 'company'; companyId: string }
  | { name: 'contact'; companyId: string; contactId: string }
  | { name: 'not-found' }

export function App() {
  const [user, setUser] = useState<User | null>(null)
  const [checkingSession, setCheckingSession] = useState(true)
  const [path, setPath] = useState(window.location.pathname)
  const [entityTitle, setEntityTitle] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    api.me()
      .then((sessionUser) => { if (active) setUser(sessionUser) })
      .catch(() => { if (active) setUser(null) })
      .finally(() => { if (active) setCheckingSession(false) })
    const onNavigate = () => {
      setEntityTitle(null)
      setPath(window.location.pathname)
    }
    const onExpired = () => setUser(null)
    window.addEventListener('popstate', onNavigate)
    window.addEventListener('session-expired', onExpired)
    return () => {
      window.removeEventListener('popstate', onNavigate)
      window.removeEventListener('session-expired', onExpired)
      active = false
    }
  }, [])

  const route = useMemo(() => parseRoute(path), [path])

  async function logout() {
    try { await api.logout() } finally { setUser(null); navigate('/') }
  }

  if (checkingSession) {
    return <main className="boot-screen"><LoadingState label="Đang kiểm tra phiên đăng nhập…" /></main>
  }
  if (!user) return <AuthPage onAuthenticated={(nextUser) => { setUser(nextUser); navigate('/') }} />

  return (
    <Layout title={resolvedRouteTitle(route, entityTitle)} user={user} onLogout={logout}>
      {route.name === 'companies' && <CompanyListPage />}
      {route.name === 'create' && <CreateCompanyPage />}
      {route.name === 'import' && <ImportPage />}
      {route.name === 'settings' && <SettingsPage />}
      {route.name === 'company' && <CompanyDetailPage companyId={route.companyId} onTitleChange={setEntityTitle} />}
      {route.name === 'contact' && <ContactPage companyId={route.companyId} contactId={route.contactId} onTitleChange={setEntityTitle} />}
      {route.name === 'not-found' && <NotFound />}
    </Layout>
  )
}

function parseRoute(path: string): Route {
  const segments = path.replace(/^\/+|\/+$/g, '').split('/').filter(Boolean)
  if (segments.length === 0 || (segments.length === 1 && segments[0] === 'companies')) return { name: 'companies' }
  if (segments.length === 1 && segments[0] === 'settings') return { name: 'settings' }
  if (segments[0] !== 'companies') return { name: 'not-found' }
  if (segments.length === 2 && segments[1] === 'new') return { name: 'create' }
  if (segments.length === 2 && segments[1] === 'import') return { name: 'import' }
  if (segments.length === 2) return { name: 'company', companyId: segments[1] }
  if (segments.length === 4 && segments[2] === 'contacts') return { name: 'contact', companyId: segments[1], contactId: segments[3] }
  return { name: 'not-found' }
}

function routeTitle(route: Route): string {
  return ({ companies: 'Danh sách công ty', create: 'Thêm công ty', import: 'Import CSV', settings: 'Cài đặt', company: '', contact: '', 'not-found': 'Không tìm thấy' } as const)[route.name]
}

function resolvedRouteTitle(route: Route, entityTitle: string | null): string {
  return entityTitle || routeTitle(route) || 'Đang tải…'
}

function NotFound() {
  return <div className="card empty-state"><h1>Không tìm thấy trang</h1><p>Đường dẫn này không tồn tại.</p><button className="button primary" type="button" onClick={() => navigate('/')}>Về danh sách công ty</button></div>
}
