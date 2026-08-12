import type { ReactNode } from 'react'
import type { User } from '../types'
import { navigate } from '../lib/navigation'

interface LayoutProps {
  children: ReactNode
  title: string
  user: User
  onLogout: () => Promise<void>
}

export function Layout({ children, title, user, onLogout }: LayoutProps) {
  return (
    <div className="app-shell">
      <nav className="global-nav" aria-label="Điều hướng chính">
        <div className="nav-inner">
          <button className="brand-button" type="button" onClick={() => navigate('/')}>
            HiLab Prospector
          </button>
          <div className="nav-spacer" />
          <button className="nav-link" type="button" onClick={() => navigate('/')}>
            Công ty
          </button>
          <button className="nav-link" type="button" onClick={() => navigate('/settings')}>
            Cài đặt
          </button>
          <span className="nav-user" title={user.email}>{user.email}</span>
          <button className="nav-link" type="button" onClick={() => void onLogout()}>
            Đăng xuất
          </button>
        </div>
      </nav>
      <div className="sub-nav">
        <div className="sub-nav-inner">
          <span className="sub-nav-title">{title}</span>
          <span className="sub-nav-note">Dữ liệu từ hệ thống enrichment</span>
        </div>
      </div>
      <main className="main-content">{children}</main>
      <footer className="footer">
        <div className="footer-inner">HiLab Prospector · Company enrichment &amp; opportunity discovery</div>
      </footer>
    </div>
  )
}
