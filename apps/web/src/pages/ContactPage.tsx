import { useCallback, useEffect, useState } from 'react'
import { ErrorState, LoadingState } from '../components/Feedback'
import { api, errorMessage } from '../lib/api'
import { navigate } from '../lib/navigation'
import type { Contact } from '../types'

export function ContactPage({ companyId, contactId, onTitleChange }: { companyId: string; contactId: string; onTitleChange?: (title: string) => void }) {
  const [contact, setContact] = useState<Contact | null>(null)
  const [error, setError] = useState('')

  const acceptContact = useCallback((result: Contact) => {
    setContact(result)
    setError('')
    onTitleChange?.(result.name)
  }, [onTitleChange])

  const load = useCallback(async () => {
    setError('')
    try { acceptContact(await api.contact(companyId, contactId)) } catch (caught) { setError(errorMessage(caught)) }
  }, [acceptContact, companyId, contactId])

  useEffect(() => {
    let active = true
    api.contact(companyId, contactId)
      .then((result) => { if (active) acceptContact(result) })
      .catch((caught) => { if (active) setError(errorMessage(caught)) })
    return () => { active = false }
  }, [acceptContact, companyId, contactId])

  if (error) return <ErrorState message={error} onRetry={() => void load()} />
  if (!contact) return <LoadingState label="Đang tải người liên hệ…" />

  return (
    <div className="contact-page">
      <button className="back-link" type="button" onClick={() => navigate(`/companies/${companyId}`)}>← Hồ sơ công ty</button>
      <div className="contact-hero"><div className="avatar large">{initials(contact.name)}</div><div><h1>{contact.name}</h1><p>{contact.title || 'Chưa có chức danh'}</p></div></div>
      <section className="card detail-section">
        <div className="field-grid columns-2">
          <ContactField label="LinkedIn" value={contact.linkedinUrl ? <a href={contact.linkedinUrl} target="_blank" rel="noreferrer">Xem hồ sơ</a> : null} />
          <ContactField label="Email (dự đoán)" value={contact.predictedEmail} />
          <ContactField label="Vai trò ra quyết định" value={contact.decisionMakingRole || contact.title || 'Chưa có'} />
          <ContactField label="Nguồn" value={contact.source || 'Chưa có'} />
        </div>
        {contact.predictedEmail && <p className="data-note">Email này là dữ liệu dự đoán; cần xác minh trước khi sử dụng.</p>}
      </section>
      <section className="card detail-section contact-approach">
        <h2>Gợi ý tiếp cận</h2>
        <p>{contact.decisionMakingRole || contact.title ? `Tiếp cận theo vai trò ${contact.decisionMakingRole || contact.title}. Nên nêu ngắn gọn giá trị liên quan đến trách nhiệm của họ.` : 'Tiếp cận ngắn gọn, nêu rõ vấn đề kinh doanh và lý do liên hệ.'}</p>
      </section>
    </div>
  )
}

function ContactField({ label, value }: { label: string; value: React.ReactNode }) {
  return <div className="field-item"><div className="field-label">{label}</div><div className={value ? 'field-value' : 'field-value missing'}>{value || 'Chưa có'}</div></div>
}

function initials(value: string): string { return value.split(/\s+/).filter(Boolean).slice(-2).map((part) => part[0]?.toUpperCase()).join('') }
