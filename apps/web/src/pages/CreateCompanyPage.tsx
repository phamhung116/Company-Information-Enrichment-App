import { type FormEvent, useState } from 'react'
import { InlineError } from '../components/Feedback'
import { ApiError, api, errorMessage } from '../lib/api'
import { navigate } from '../lib/navigation'

export function CreateCompanyPage() {
  const [name, setName] = useState('')
  const [website, setWebsite] = useState('')
  const [linkedin, setLinkedin] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const result = await api.createCompany({
        name: name.trim(),
        ...(website.trim() ? { website: website.trim() } : {}),
        ...(linkedin.trim() ? { linkedin: linkedin.trim() } : {}),
      })
      navigate(`/companies/${result.company.id}`)
    } catch (caught) {
      if (caught instanceof ApiError && caught.problem.code === 'DUPLICATE_COMPANY' && caught.problem.existingCompanyId) {
        setError('Công ty này đã tồn tại. Bạn có thể mở bản ghi hiện có.')
      } else {
        setError(errorMessage(caught))
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="narrow-page">
      <button className="back-link" type="button" onClick={() => navigate('/')}>← Danh sách công ty</button>
      <h1>Thêm công ty</h1>
      <p className="page-intro">Nhập thông tin nhận diện ban đầu. Công ty được tạo thủ công sẽ tự động xếp hàng enrichment.</p>
      <form className="card form-card form-stack" onSubmit={submit}>
        <label>Tên công ty *<input value={name} onChange={(event) => setName(event.target.value)} placeholder="vd: Acme Robotics" maxLength={500} required autoFocus /></label>
        <label>Website<input type="url" value={website} onChange={(event) => setWebsite(event.target.value)} placeholder="https://acme.com" /></label>
        <label>LinkedIn<input type="url" value={linkedin} onChange={(event) => setLinkedin(event.target.value)} placeholder="https://linkedin.com/company/acme" /></label>
        {error && <InlineError message={error} />}
        <div className="form-actions">
          <button className="button secondary" type="button" onClick={() => navigate('/')} disabled={submitting}>Huỷ</button>
          <button className="button primary" type="submit" disabled={submitting}>{submitting ? 'Đang tạo…' : 'Thêm & enrich'}</button>
        </div>
      </form>
    </div>
  )
}
