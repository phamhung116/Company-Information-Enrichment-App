import { type FormEvent, useEffect, useState } from 'react'
import { ErrorState, LoadingState } from '../components/Feedback'
import { api, errorMessage } from '../lib/api'

export function SettingsPage() {
  const [prompt, setPrompt] = useState('')
  const [version, setVersion] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  async function loadPrompt() {
    setLoading(true)
    setError('')
    try {
      const configuration = await api.opportunityPrompt()
      setPrompt(configuration.content)
      setVersion(configuration.version)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    let active = true
    api.opportunityPrompt()
      .then((configuration) => {
        if (!active) return
        setPrompt(configuration.content)
        setVersion(configuration.version)
        setError('')
      })
      .catch((caught) => { if (active) setError(errorMessage(caught)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [])

  async function savePrompt(event: FormEvent) {
    event.preventDefault()
    if (!prompt.trim()) {
      setError('Prompt không được để trống.')
      return
    }

    setSaving(true)
    setError('')
    setMessage('')
    try {
      const configuration = await api.updateOpportunityPrompt(prompt)
      setPrompt(configuration.content)
      setVersion(configuration.version)
      setMessage('Đã lưu prompt')
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSaving(false)
    }
  }

  async function restoreDefault() {
    setSaving(true)
    setError('')
    setMessage('')
    try {
      const configuration = await api.resetOpportunityPrompt()
      setPrompt(configuration.content)
      setVersion(configuration.version)
      setMessage('Đã khôi phục mặc định')
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="settings-page">
      <h1>Cài đặt</h1>
      <p className="page-intro">Prompt dùng để AI phân tích và đưa ra cơ hội hợp tác với mỗi công ty. Có thể chỉnh sửa tuỳ theo dịch vụ muốn chào bán.</p>

      {loading ? <LoadingState label="Đang tải prompt..." /> : error && !prompt ? (
        <ErrorState message={error} onRetry={() => void loadPrompt()} />
      ) : (
        <form className="card settings-card" onSubmit={savePrompt}>
          <label htmlFor="opportunity-prompt">Prompt phân tích cơ hội</label>
          <textarea
            id="opportunity-prompt"
            rows={12}
            value={prompt}
            onChange={(event) => { setPrompt(event.target.value); setMessage('') }}
            disabled={saving}
            maxLength={20_000}
          />
          {error && <div className="inline-error" role="alert">{error}</div>}
          <div className="settings-actions">
            <button className="reset-prompt" type="button" onClick={() => void restoreDefault()} disabled={saving}>
              Khôi phục mặc định
            </button>
            <div className="settings-save">
              {message && <span role="status">{message}</span>}
              {version !== null && !message && <span>Phiên bản {version}</span>}
              <button className="button primary" type="submit" disabled={saving || !prompt.trim()}>
                {saving ? 'Đang lưu...' : 'Lưu'}
              </button>
            </div>
          </div>
        </form>
      )}
    </div>
  )
}
