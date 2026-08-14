import { type FormEvent, useState } from 'react'
import { api, errorMessage } from '../lib/api'
import type { User } from '../types'
import { InlineError } from '../components/Feedback'

interface AuthPageProps {
  onAuthenticated: (user: User) => void
}

export function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const user = mode === 'login' ? await api.login(email, password) : await api.register(email, password)
      onAuthenticated(user)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSubmitting(false)
    }
  }

  function changeMode(nextMode: 'login' | 'register') {
    setMode(nextMode)
    setError('')
  }

  return (
    <main className="auth-page">
      <div className="auth-wrap">
        <header className="auth-heading">
          <div className="auth-logo" aria-hidden="true">H</div>
          <h1>HiLab Prospector</h1>
          <p>Làm giàu dữ liệu công ty &amp; tìm cơ hội hợp tác</p>
        </header>
        <section className="card auth-card">
          <div className="segmented" role="tablist" aria-label="Chọn phương thức xác thực">
            <button className={mode === 'login' ? 'active' : ''} role="tab" aria-selected={mode === 'login'} type="button" onClick={() => changeMode('login')}>Đăng nhập</button>
            <button className={mode === 'register' ? 'active' : ''} role="tab" aria-selected={mode === 'register'} type="button" onClick={() => changeMode('register')}>Đăng ký</button>
          </div>
          <form className="form-stack" onSubmit={submit}>
            <label>
              Email
              <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="ban@hilab.asia" autoComplete="email" pattern="[^@\s]+@hilab\.asia" title="Chỉ sử dụng email @hilab.asia" required />
              <span className="field-help">Chỉ sử dụng email nội bộ @hilab.asia</span>
            </label>
            <label>
              Mật khẩu
              <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Tối thiểu 8 ký tự" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={8} required />
            </label>
            {error && <InlineError message={error} />}
            <button className="button primary full" type="submit" disabled={submitting}>
              {submitting ? 'Đang xử lý…' : mode === 'login' ? 'Đăng nhập' : 'Tạo tài khoản'}
            </button>
          </form>
        </section>
      </div>
    </main>
  )
}
