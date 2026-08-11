import { useCallback, useEffect, useState } from 'react'
import { ErrorState, LoadingState } from '../components/Feedback'
import { FieldGrid } from '../components/FieldGrid'
import { StatusBadge } from '../components/StatusBadge'
import { api, errorMessage } from '../lib/api'
import { navigate } from '../lib/navigation'
import type { CanonicalCompanyFields, CompanyDetail } from '../types'

export function CompanyDetailPage({ companyId }: { companyId: string }) {
  const [company, setCompany] = useState<CompanyDetail | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try { setCompany(await api.company(companyId)) } catch (caught) { setError(errorMessage(caught)) }
  }, [companyId])

  useEffect(() => {
    let active = true
    api.company(companyId)
      .then((result) => { if (active) { setCompany(result); setError('') } })
      .catch((caught) => { if (active) setError(errorMessage(caught)) })
    return () => { active = false }
  }, [companyId])

  if (error) return <ErrorState message={error} onRetry={() => void load()} />
  if (!company) return <LoadingState label="Đang tải hồ sơ công ty…" />

  const fields = company.canonicalFields
  const assessment = company.opportunityAssessment
  return (
    <>
      <button className="back-link" type="button" onClick={() => navigate('/')}>← Danh sách công ty</button>
      <div className="detail-hero">
        <div>
          <div className="eyebrow"><StatusBadge status={company.enrichmentStatus} /></div>
          <h1>{fields.name}</h1>
          <div className="company-links">
            {fields.website && <ExternalLink href={fields.website}>{shortUrl(fields.website)}</ExternalLink>}
            {fields.linkedin && <ExternalLink href={fields.linkedin}>LinkedIn</ExternalLink>}
          </div>
        </div>
        <div className="updated-at">Cập nhật {formatDate(company.updatedAt)}</div>
      </div>

      {assessment && (
        <section className="card opportunity-card">
          <div className="score-block"><strong>{assessment.fitScore}</strong><span>Fit score / 100</span><span className={`budget-chip ${assessment.budgetSignal.toLowerCase()}`}>Budget: {assessment.budgetSignal}</span></div>
          <div className="opportunity-copy">
            <h2>Cơ hội hợp tác</h2>
            <div className="chip-list">
              {assessment.opportunityTypes.length ? assessment.opportunityTypes.map((item) => <span className="chip" key={item}>{opportunityLabel(item)}</span>) : <span className="muted">Chưa xác định cơ hội phù hợp</span>}
            </div>
            <p>{assessment.callBrief || fields.bgCallBrief || 'Chưa có call brief.'}</p>
          </div>
        </section>
      )}

      <section className="card detail-section">
        <h2>Nguồn dữ liệu</h2>
        <p className="section-note">Nguồn đã được thu thập và trạng thái riêng của từng lần xử lý.</p>
        {company.sources.length ? (
          <div className="source-list">
            {company.sources.map((source) => (
              <div className="source-row" key={source.id}>
                <strong>{sourceLabel(source.source)}</strong>
                <div className="source-target">{source.addressOrIdentifier ? <ExternalLink href={source.addressOrIdentifier}>{shortUrl(source.addressOrIdentifier)}</ExternalLink> : '—'}</div>
                <StatusBadge status={source.status} />
                {source.failureReason && <span className="source-error">{source.failureReason}</span>}
              </div>
            ))}
          </div>
        ) : <p className="empty-inline">Chưa có lần thu thập nguồn nào.</p>}
      </section>

      <FieldGrid title="Thông tin công ty" items={companyInfo(fields)} />
      <FieldGrid title="Tài chính & quy mô" items={financialInfo(fields)} />
      <FieldGrid title="Bối cảnh kinh doanh" items={backgroundInfo(fields)} />

      <div className="detail-split">
        <section className="card detail-section">
          <h2>Tín hiệu gần đây</h2>
          {company.signals.length ? <div className="signal-list">{company.signals.map((signal) => <div className="signal-item" key={signal.id}><span>{signal.type}</span><p>{signal.summary}</p></div>)}</div> : <p className="empty-inline">Chưa có tín hiệu được thu thập.</p>}
        </section>
        <section className="card detail-section">
          <h2>Người liên hệ</h2>
          {company.people.length ? <div className="people-list">{company.people.map((person) => (
            <button type="button" className="person-row" key={person.id} onClick={() => navigate(`/companies/${company.id}/contacts/${person.id}`)}>
              <span className="avatar">{initials(person.name)}</span><span><strong>{person.name}</strong><small>{person.title || 'Chưa có chức danh'}</small></span><span className="chevron">›</span>
            </button>
          ))}</div> : <p className="empty-inline">Chưa có người liên hệ.</p>}
        </section>
      </div>
    </>
  )
}

function companyInfo(f: CanonicalCompanyFields) {
  return [
    { label: 'Tên công ty', value: f.name }, { label: 'Ngành', value: f.industry },
    { label: 'Website', value: f.website }, { label: 'LinkedIn', value: f.linkedin },
    { label: 'Facebook', value: f.facebook }, { label: 'Twitter', value: f.twitter },
    { label: 'Điện thoại', value: f.companyPhone }, { label: 'Năm thành lập', value: f.foundedYear },
    { label: 'Địa chỉ', value: [f.street, f.city, f.state, f.postcode, f.country].filter(Boolean).join(', ') },
    { label: 'Công ty mẹ', value: f.parentCompanyName }, { label: 'SIC', value: join(f.sicCodes) },
    { label: 'NAICS', value: join(f.naicsCodes) }, { label: 'Từ khoá', value: join(f.keywords) },
    { label: 'Công nghệ', value: join(f.technologies) },
  ]
}

function financialInfo(f: CanonicalCompanyFields) {
  return [
    { label: 'Nhân sự', value: formatNumber(f.employeeCount) }, { label: 'Điểm bán lẻ', value: formatNumber(f.retailLocations) },
    { label: 'Doanh thu năm', value: formatMoney(f.annualRevenueUsd) }, { label: 'Tổng vốn gọi', value: formatMoney(f.totalFunding) },
    { label: 'Vòng gọi vốn gần nhất', value: f.latestFundingRound }, { label: 'Số tiền vòng gần nhất', value: formatMoney(f.latestFundingAmount) },
    { label: 'Ngày gọi vốn gần nhất', value: f.lastRaisedAt ? formatDate(f.lastRaisedAt) : null }, { label: 'Budget signal', value: f.budgetSignal },
  ]
}

function backgroundInfo(f: CanonicalCompanyFields) {
  return [
    { label: 'Tóm tắt', value: f.bgSummary }, { label: 'Tổng quan', value: f.bgOverview },
    { label: 'Mô hình kinh doanh', value: f.bgBusinessModel }, { label: 'Thị trường & tăng trưởng', value: f.bgMarketGrowth },
    { label: 'Đội ngũ công nghệ', value: f.bgTechTeam }, { label: 'Bối cảnh công nghệ', value: f.bgTechLandscape },
    { label: 'Pain points', value: f.bgPainPoints }, { label: 'Roadmap', value: f.bgRoadmap },
    { label: 'Ghi chú fit', value: f.fitNote }, { label: 'BANT timeline', value: f.bantTimeline },
    { label: 'Bằng chứng ngân sách', value: f.budgetEvidence }, { label: 'Tech stack đánh giá', value: join(f.techStack) },
  ]
}

function ExternalLink({ href, children }: { href: string; children: string }) {
  const safeHref = /^https?:\/\//i.test(href) ? href : `https://${href}`
  return <a href={safeHref} target="_blank" rel="noreferrer">{children}</a>
}

function shortUrl(value: string): string { return value.replace(/^https?:\/\//, '').replace(/\/$/, '') }
function join(value: string[] | null): string | null { return value?.join(', ') || null }
function formatNumber(value: number | null): string | null { return value === null ? null : value.toLocaleString('vi-VN') }
function formatMoney(value: number | null): string | null { return value === null ? null : new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(value) }
function formatDate(value: string): string { return new Intl.DateTimeFormat('vi-VN', { dateStyle: 'medium' }).format(new Date(value)) }
function initials(value: string): string { return value.split(/\s+/).filter(Boolean).slice(-2).map((part) => part[0]?.toUpperCase()).join('') }
function sourceLabel(value: string): string { return ({ WEBSITE: 'Website', LINKEDIN: 'LinkedIn', CAREERS: 'Tuyển dụng', NEWS: 'Tin tức' } as Record<string, string>)[value] || value }
function opportunityLabel(value: string): string { return ({ STAFF_AUG: 'Staff augmentation', AI_PLATFORM: 'AI platform', PROJECT_BASED: 'Project-based', SOLUTION_PARTNER: 'Solution partner' } as Record<string, string>)[value] || value }
