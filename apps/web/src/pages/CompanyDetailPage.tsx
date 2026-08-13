import { useCallback, useEffect, useState } from 'react'
import { ErrorState, LoadingState } from '../components/Feedback'
import { FieldGrid } from '../components/FieldGrid'
import { StatusBadge } from '../components/StatusBadge'
import { api, errorMessage } from '../lib/api'
import { navigate } from '../lib/navigation'
import type { CanonicalCompanyFields, CompanyDetail, FieldEvidence, OpportunityAssessment, SourceAttempt } from '../types'

const SOURCE_TYPES = ['WEBSITE', 'LINKEDIN', 'CAREERS', 'NEWS'] as const

export function CompanyDetailPage({ companyId, onTitleChange }: { companyId: string; onTitleChange?: (title: string) => void }) {
  const [company, setCompany] = useState<CompanyDetail | null>(null)
  const [error, setError] = useState('')
  const [startingEnrichment, setStartingEnrichment] = useState(false)
  const [actionError, setActionError] = useState('')

  const acceptCompany = useCallback((result: CompanyDetail) => {
    setCompany(result)
    setError('')
    onTitleChange?.(result.canonicalFields.name)
  }, [onTitleChange])

  const load = useCallback(async () => {
    setError('')
    try { acceptCompany(await api.company(companyId)) } catch (caught) { setError(errorMessage(caught)) }
  }, [acceptCompany, companyId])

  useEffect(() => {
    let active = true
    api.company(companyId)
      .then((result) => { if (active) acceptCompany(result) })
      .catch((caught) => { if (active) setError(errorMessage(caught)) })
    return () => { active = false }
  }, [acceptCompany, companyId])

  useEffect(() => {
    if (company?.enrichmentStatus !== 'ENRICHING') return

    const timer = window.setInterval(() => {
      api.company(companyId)
        .then(acceptCompany)
        .catch(() => undefined)
    }, 2_000)
    return () => window.clearInterval(timer)
  }, [acceptCompany, company?.enrichmentStatus, companyId])

  async function startEnrichment() {
    setStartingEnrichment(true)
    setActionError('')
    try {
      await api.startEnrichment(companyId)
      setCompany((current) => current ? { ...current, enrichmentStatus: 'ENRICHING' } : current)
    } catch (caught) {
      setActionError(errorMessage(caught))
    } finally {
      setStartingEnrichment(false)
    }
  }

  if (error) return <ErrorState message={error} onRetry={() => void load()} />
  if (!company) return <LoadingState label="Đang tải hồ sơ công ty…" />

  const fields = company.canonicalFields
  const assessment = company.opportunityAssessment
  const sources = sourceRows(company.sources, fields)

  return (
    <>
      <button className="back-link" type="button" onClick={() => navigate('/')}>← Danh sách công ty</button>
      <div className="detail-hero">
        <div>
          <h1>{fields.name}</h1>
          <div className="company-links">
            {fields.website && <ExternalLink href={fields.website}>{shortUrl(fields.website)}</ExternalLink>}
            {fields.linkedin && <ExternalLink href={fields.linkedin}>LinkedIn</ExternalLink>}
          </div>
        </div>
        {company.enrichmentStatus === 'PENDING' && (
          <button className="button primary enrich-now" type="button" onClick={() => void startEnrichment()} disabled={startingEnrichment}>
            {startingEnrichment ? 'Đang bắt đầu…' : 'Enrich ngay'}
          </button>
        )}
      </div>
      {actionError && <p className="inline-error detail-action-error" role="alert">{actionError}</p>}

      {company.enrichmentStatus === 'ENRICHING' && (
        <section className="enrichment-progress" aria-live="polite">
          <strong>Đang làm giàu dữ liệu</strong>
          <span>Đang enrich…</span>
        </section>
      )}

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
        <h2>Nguồn cào dữ liệu</h2>
        <p className="section-note">Các trang hệ thống crawl để làm giàu thông tin, kèm trạng thái.</p>
        <div className="source-list">
          {sources.map((source) => (
            <div className="source-row" key={source.type}>
              <strong>{sourceLabel(source.type)}</strong>
              <div className="source-target">{source.target ? <ExternalLink href={source.target}>{shortUrl(source.target)}</ExternalLink> : <span className="missing-value" aria-label="Chưa có địa chỉ nguồn">—</span>}</div>
              <StatusBadge status={source.status} />
              {source.failureReason && <span className="source-error">{source.failureReason}</span>}
            </div>
          ))}
        </div>
      </section>

      <FieldGrid title="Liên hệ & mạng xã hội" items={contactAndSocialInfo(fields)} />
      <FieldGrid title="Quy mô & phân loại" items={scaleAndClassificationInfo(fields, company.additionalFields)} />
      <FieldGrid title="Tài chính" items={financialInfo(fields)} />
      <FieldGrid title="Đánh giá AI" items={aiAssessmentInfo(fields, assessment, company.sources)} />
      <FieldGrid title="Bối cảnh (AI tổng hợp)" items={backgroundInfo(fields, assessment, company.sources)} columns={1} />

      <div className="detail-split">
        <section className="card detail-section">
          <h2>Tín hiệu gần đây</h2>
          {company.signals.length ? (
            <div className="signal-list">
              {company.signals.map((signal) => (
                <article className="signal-card" key={signal.id}>
                  <div className="signal-card-head">
                    <strong>{signal.type}</strong>
                    <span>{formatSignalDate(signal.observedAt)}</span>
                  </div>
                  <p className="signal-card-summary">{signal.summary}</p>
                  <div className="signal-card-source">
                    <span className="field-label">Source</span>
                    {signal.sourceUrl ? (
                      <a href={signal.sourceUrl} target="_blank" rel="noreferrer">
                        {shortUrl(signal.sourceUrl)}
                      </a>
                    ) : (
                      <span className="missing-value" aria-label="Chưa có nguồn">—</span>
                    )}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <p className="empty-inline">Chưa có tín hiệu được thu thập.</p>
          )}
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

function contactAndSocialInfo(f: CanonicalCompanyFields) {
  return [
    { label: 'Website', value: f.website }, { label: 'LinkedIn', value: f.linkedin },
    { label: 'Facebook', value: f.facebook }, { label: 'Twitter / X', value: f.twitter },
    { label: 'Điện thoại', value: f.companyPhone }, { label: 'Địa chỉ', value: f.street },
    { label: 'Thành phố', value: f.city }, { label: 'Quốc gia', value: f.country },
    { label: 'Postcode', value: f.postcode },
  ]
}

function scaleAndClassificationInfo(f: CanonicalCompanyFields, additionalFields: Record<string, unknown>) {
  return [
    { label: 'Ngành', value: f.industry }, { label: 'Nhân sự', value: employeeCountValue(f.employeeCount, additionalFields) },
    { label: 'Năm thành lập', value: f.foundedYear }, { label: 'SIC codes', value: join(f.sicCodes) },
    { label: 'NAICS codes', value: join(f.naicsCodes) }, { label: 'Công ty mẹ', value: f.parentCompanyName },
    { label: 'Từ khoá', value: join(f.keywords) }, { label: 'Công nghệ (phát hiện)', value: join(f.technologies) },
    { label: 'Điểm bán lẻ', value: formatNumber(f.retailLocations) },
  ]
}

function financialInfo(f: CanonicalCompanyFields) {
  return [
    { label: 'Doanh thu năm (USD)', value: formatMoney(f.annualRevenueUsd) }, { label: 'Tổng funding', value: formatMoney(f.totalFunding) },
    { label: 'Vòng gần nhất', value: f.latestFundingRound }, { label: 'Số tiền vòng gần nhất', value: formatMoney(f.latestFundingAmount) },
    { label: 'Ngày gọi vốn gần nhất', value: f.lastRaisedAt ? formatDate(f.lastRaisedAt) : null },
  ]
}

function aiAssessmentInfo(f: CanonicalCompanyFields, assessment: OpportunityAssessment | null, sources: SourceAttempt[]) {
  return [
    evidenceItem('Fit score', assessment?.fitScore ?? f.fitScore, 'fitScore', assessment, sources),
    evidenceItem('Giai đoạn', assessment?.companyStage ?? f.companyStage, 'companyStage', assessment, sources),
    evidenceItem('Tín hiệu ngân sách', assessment?.budgetSignal ?? f.budgetSignal, 'budgetSignal', assessment, sources),
    evidenceItem('Loại cơ hội', join(assessment?.opportunityTypes ?? f.potentialFit), 'opportunityTypes', assessment, sources),
    evidenceItem('Tech stack (phân loại)', join(assessment?.techStack ?? f.techStack), 'techStack', assessment, sources),
    evidenceItem('BANT timeline', assessment?.bantTimeline ?? f.bantTimeline, 'bantTimeline', assessment, sources),
    evidenceItem('Bằng chứng ngân sách', assessment?.budgetEvidence ?? f.budgetEvidence, 'budgetEvidence', assessment, sources),
    evidenceItem('Ghi chú fit', assessment?.fitNote ?? f.fitNote, 'fitNote', assessment, sources),
  ]
}

function backgroundInfo(f: CanonicalCompanyFields, assessment: OpportunityAssessment | null, sources: SourceAttempt[]) {
  const background = assessment?.background
  return [
    evidenceItem('Tóm tắt', background?.summary ?? f.bgSummary, 'background.summary', assessment, sources),
    evidenceItem('Tổng quan', background?.overview ?? f.bgOverview, 'background.overview', assessment, sources),
    evidenceItem('Mô hình kinh doanh', background?.businessModel ?? f.bgBusinessModel, 'background.businessModel', assessment, sources),
    evidenceItem('Thị trường & tăng trưởng', background?.marketGrowth ?? f.bgMarketGrowth, 'background.marketGrowth', assessment, sources),
    evidenceItem('Đội ngũ kỹ thuật', background?.techTeam ?? f.bgTechTeam, 'background.techTeam', assessment, sources),
    evidenceItem('Hạ tầng công nghệ', background?.techLandscape ?? f.bgTechLandscape, 'background.techLandscape', assessment, sources),
    evidenceItem('Pain points', background?.painPoints ?? f.bgPainPoints, 'background.painPoints', assessment, sources),
    evidenceItem('Roadmap', background?.roadmap ?? f.bgRoadmap, 'background.roadmap', assessment, sources),
    evidenceItem('Call brief', assessment?.callBrief ?? f.bgCallBrief, 'callBrief', assessment, sources),
  ]
}

function evidenceItem(
  label: string,
  value: string | number | null | undefined,
  fieldPath: string,
  assessment: OpportunityAssessment | null,
  sources: SourceAttempt[],
) {
  const evidence = assessment?.fieldEvidence?.find((item) => item.fieldPath === fieldPath)
  return { label, value, detail: evidence ? <EvidenceDetails label={label} evidence={evidence} sources={sources} /> : undefined }
}

function EvidenceDetails({ label, evidence, sources }: { label: string; evidence: FieldEvidence; sources: SourceAttempt[] }) {
  return (
    <details className="evidence-details">
      <summary aria-label={`Kiểm chứng ${label}`}>Kiểm chứng</summary>
      <div className="evidence-panel">
        <div className="evidence-meta">
          <span className={`evidence-status ${evidence.evidenceStatus.toLowerCase()}`}>{evidenceStatusLabel(evidence.evidenceStatus)}</span>
          <span>Độ tin cậy: {Math.round(evidence.confidence * 100)}%</span>
        </div>
        <p>{evidence.reason}</p>
        {evidence.evidenceRefs.length > 0 && (
          <ul>
            {evidence.evidenceRefs.map((reference) => {
              const source = sourceForEvidence(reference, sources)
              return (
                <li key={reference}>
                  {source?.addressOrIdentifier
                    ? <ExternalLink href={source.addressOrIdentifier}>{sourceLabel(source.source)}</ExternalLink>
                    : <span>{source ? sourceLabel(source.source) : reference}</span>}
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </details>
  )
}

function sourceForEvidence(reference: string, sources: SourceAttempt[]): SourceAttempt | undefined {
  const prefix = 'source-attempt:'
  return reference.startsWith(prefix) ? sources.find((source) => source.id === reference.slice(prefix.length)) : undefined
}

function evidenceStatusLabel(value: FieldEvidence['evidenceStatus']): string {
  return ({ VERIFIED: 'Đã xác minh', DETECTED: 'Đã phát hiện', INFERRED: 'Suy luận', UNKNOWN: 'Chưa đủ dữ liệu' })[value]
}

function sourceRows(attempts: SourceAttempt[], fields: CanonicalCompanyFields) {
  return SOURCE_TYPES.map((type) => {
    const attempt = [...attempts].reverse().find((item) => item.source === type)
    const fallbackTarget = type === 'WEBSITE' ? fields.website : type === 'LINKEDIN' ? fields.linkedin : null
    return {
      type,
      target: attempt?.addressOrIdentifier || fallbackTarget,
      status: attempt?.status || 'WAITING',
      failureReason: attempt?.failureReason || null,
    }
  })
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
function formatSignalDate(value: string): string { return new Intl.DateTimeFormat('vi-VN', { dateStyle: 'medium' }).format(new Date(value)) }
function initials(value: string): string { return value.split(/\s+/).filter(Boolean).slice(-2).map((part) => part[0]?.toUpperCase()).join('') }
function sourceLabel(value: string): string { return ({ WEBSITE: 'Website', LINKEDIN: 'LinkedIn', CAREERS: 'Tuyển dụng', NEWS: 'Tin tức' } as Record<string, string>)[value] || value }
function opportunityLabel(value: string): string { return ({ STAFF_AUG: 'Staff augmentation', AI_PLATFORM: 'AI platform', PROJECT_BASED: 'Project-based', SOLUTION_PARTNER: 'Solution partner' } as Record<string, string>)[value] || value }

function employeeCountValue(employeeCount: number | null, additionalFields: Record<string, unknown>): string | null {
  if (employeeCount !== null) return employeeCount.toLocaleString('vi-VN')
  const formatted = additionalFields?.employeeCountFormatted
  return typeof formatted === 'string' && formatted.trim() ? formatted : null
}
