import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { ErrorState, LoadingState } from '../components/Feedback'
import { FieldGrid } from '../components/FieldGrid'
import { StatusBadge } from '../components/StatusBadge'
import { api, errorMessage } from '../lib/api'
import { navigate } from '../lib/navigation'
import { validateSourceUrl } from '../lib/urlValidation'
import type { CanonicalCompanyFields, CompanyDetail, CompanyUpdatePayload, FieldEvidence, OpportunityAssessment, SourceAttempt, SourceTargets } from '../types'

const SOURCE_TYPES = ['WEBSITE', 'LINKEDIN', 'CAREERS', 'NEWS'] as const

type SourceType = typeof SOURCE_TYPES[number]
type SourceTargetKey = keyof SourceTargets
type EditableFieldKey = Exclude<keyof CompanyUpdatePayload, 'sourceTargets'>
type EditableKind = 'text' | 'url' | 'number' | 'date' | 'list'
interface EditableFieldDefinition {
  field: EditableFieldKey
  label: string
  value: string | number | null
  rawValue: string | number | string[] | null
  kind: EditableKind
}
type ProgressState = 'waiting' | 'active' | 'completed' | 'failed' | 'skipped'

export function CompanyDetailPage({ companyId, onTitleChange }: { companyId: string; onTitleChange?: (title: string) => void }) {
  const [company, setCompany] = useState<CompanyDetail | null>(null)
  const [error, setError] = useState('')
  const [startingEnrichment, setStartingEnrichment] = useState(false)
  const [retryingAi, setRetryingAi] = useState(false)
  const [actionError, setActionError] = useState('')
  const [editing, setEditing] = useState<{ field: EditableFieldKey; draft: string } | null>(null)
  const [editingSource, setEditingSource] = useState<{ source: SourceType; draft: string } | null>(null)
  const [savingField, setSavingField] = useState(false)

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
    if (!company || !isProcessing(company)) return

    const timer = window.setInterval(() => {
      api.company(companyId)
        .then(acceptCompany)
        .catch(() => undefined)
    }, 2_000)
    return () => window.clearInterval(timer)
  }, [acceptCompany, company, companyId])

  async function startEnrichment() {
    setStartingEnrichment(true)
    setActionError('')
    try {
      const job = await api.startEnrichment(companyId)
      setCompany((current) => current ? {
        ...current,
        enrichmentProgress: {
          jobId: job.id, jobType: job.jobType, jobStatus: job.status,
          parentJobId: job.parentJobId, analysisStatus: null, analysisTrigger: null,
        },
      } : current)
    } catch (caught) {
      setActionError(errorMessage(caught))
    } finally {
      setStartingEnrichment(false)
    }
  }

  async function retryAi() {
    setRetryingAi(true)
    setActionError('')
    try {
      const job = await api.retryCompanyAi(companyId)
      setCompany((current) => current ? {
        ...current,
        enrichmentProgress: {
          jobId: job.id, jobType: job.jobType, jobStatus: job.status,
          parentJobId: job.parentJobId, analysisStatus: null, analysisTrigger: null,
        },
      } : current)
    } catch (caught) {
      setActionError(errorMessage(caught))
    } finally {
      setRetryingAi(false)
    }
  }

  async function retryEnrichment() {
    if (!company) return
    const retrySources = retryableSourceTypes(company)
    const parentAttempt = company.sources[company.sources.length - 1]
    if (retrySources.length === 0 || !parentAttempt) return

    setStartingEnrichment(true)
    setActionError('')
    try {
      const job = await api.retrySources(parentAttempt.owningJobId, retrySources)
      setCompany((current) => current ? {
        ...current,
        enrichmentProgress: {
          jobId: job.id, jobType: job.jobType, jobStatus: job.status,
          parentJobId: job.parentJobId, selectedRetrySources: retrySources,
          analysisStatus: null, analysisTrigger: null,
        },
      } : current)
    } catch (caught) {
      setActionError(errorMessage(caught))
    } finally {
      setStartingEnrichment(false)
    }
  }

  async function saveField(event: FormEvent, field: EditableFieldDefinition) {
    event.preventDefault()
    if (!editing || editing.field !== field.field) return
    setSavingField(true)
    setActionError('')
    try {
      const value = parseEditableValue(editing.draft, field.kind)
      acceptCompany(await api.updateCompany(companyId, { [field.field]: value } as CompanyUpdatePayload))
      setEditing(null)
    } catch (caught) {
      setActionError(errorMessage(caught))
    } finally {
      setSavingField(false)
    }
  }

  async function saveSourceTarget(event: FormEvent, source: SourceType) {
    event.preventDefault()
    if (!editingSource || editingSource.source !== source) return
    setActionError('')
    const validationError = validateSourceUrl(source, editingSource.draft)
    if (validationError) {
      setActionError(validationError)
      return
    }
    setSavingField(true)
    try {
      const key = source.toLowerCase() as SourceTargetKey
      const value = editingSource.draft.trim() || null
      acceptCompany(await api.updateCompany(companyId, { sourceTargets: { [key]: value } }))
      setEditingSource(null)
    } catch (caught) {
      setActionError(errorMessage(caught))
    } finally {
      setSavingField(false)
    }
  }

  if (error) return <ErrorState message={error} onRetry={() => void load()} />
  if (!company) return <LoadingState label="Đang tải hồ sơ công ty…" />

  const fields = company.canonicalFields
  const assessment = company.opportunityAssessment
  const sources = sourceRows(company)
  const processing = isProcessing(company)
  const canRetryAi = !processing && hasEnrichedData(company)
  const canRetryEnrichment = !processing && retryableSourceTypes(company).length > 0
  const editableItems = (items: EditableFieldDefinition[]) => items.map((item) => {
    const isEditing = editing?.field === item.field
    return {
      label: item.label,
      value: item.value,
      action: !isEditing ? (
        <button
          className="field-edit-button"
          type="button"
          aria-label={`Chỉnh sửa ${item.label}`}
          title={processing ? 'Chờ enrichment hoàn tất để chỉnh sửa' : `Chỉnh sửa ${item.label}`}
          disabled={processing || savingField}
          onClick={() => setEditing({ field: item.field, draft: serializeEditableValue(item.rawValue) })}
        >
          <PencilIcon />
        </button>
      ) : null,
      editor: isEditing ? (
        <form className="field-editor" onSubmit={(event) => void saveField(event, item)}>
          <input
            type={item.kind === 'number' ? 'number' : item.kind === 'date' ? 'date' : item.kind === 'url' ? 'url' : 'text'}
            value={editing.draft}
            onChange={(event) => setEditing({ field: item.field, draft: event.target.value })}
            min={item.kind === 'number' ? 0 : undefined}
            autoFocus
          />
          <div className="field-editor-actions">
            <button className="field-apply" type="submit" disabled={savingField}>Áp dụng</button>
            <button className="field-cancel" type="button" disabled={savingField} onClick={() => setEditing(null)}>Hủy</button>
          </div>
        </form>
      ) : undefined,
    }
  })
  const nameField = editable('name', 'Tên công ty', fields.name)
  const nameIsEditing = editing?.field === 'name'

  return (
    <>
      <button className="back-link" type="button" onClick={() => navigate('/')}>← Danh sách công ty</button>
      <div className="detail-hero">
        <div>
          <div className="detail-title-row">
            {nameIsEditing ? (
              <form className="title-editor" onSubmit={(event) => void saveField(event, nameField)}>
                <input value={editing.draft} onChange={(event) => setEditing({ field: 'name', draft: event.target.value })} autoFocus required />
                <button className="field-apply" type="submit" disabled={savingField}>Áp dụng</button>
                <button className="field-cancel" type="button" disabled={savingField} onClick={() => setEditing(null)}>Hủy</button>
              </form>
            ) : (
              <>
                <h1>{fields.name}</h1>
                <button className="title-edit-button" type="button" aria-label="Chỉnh sửa Tên công ty" disabled={processing || savingField} onClick={() => setEditing({ field: 'name', draft: fields.name })}><PencilIcon /></button>
              </>
            )}
          </div>
          <div className="company-links">
            {fields.website && <ExternalLink href={fields.website}>{shortUrl(fields.website)}</ExternalLink>}
            {fields.linkedin && <ExternalLink href={fields.linkedin}>LinkedIn</ExternalLink>}
          </div>
        </div>
        <div className="detail-hero-actions">
        {!processing && company.enrichmentStatus === 'PENDING' && !company.enrichmentProgress && (
          <button className="button primary enrich-now" type="button" onClick={() => void startEnrichment()} disabled={startingEnrichment}>
            {startingEnrichment ? 'Đang bắt đầu…' : 'Enrich ngay'}
          </button>
        )}
        {canRetryEnrichment && (
          <button className="button secondary retry-enrichment" type="button" onClick={() => void retryEnrichment()} disabled={startingEnrichment}>
            {startingEnrichment ? 'Đang xếp hàng…' : 'Retry enrich'}
          </button>
        )}
        {canRetryAi && (
          <button className="button secondary retry-ai" type="button" onClick={() => void retryAi()} disabled={retryingAi}>
            {retryingAi ? 'Đang xếp hàng…' : 'Chạy lại AI'}
          </button>
        )}
        </div>
      </div>
      {actionError && <p className="inline-error detail-action-error" role="alert">{actionError}</p>}

      {(processing || company.enrichmentProgress?.jobStatus === 'FAILED') && <EnrichmentProgressPanel company={company} />}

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
              <div className="source-target">
                {editingSource?.source === source.type ? (
                  <form className="source-editor" onSubmit={(event) => void saveSourceTarget(event, source.type)}>
                    <input type="url" value={editingSource.draft} onChange={(event) => setEditingSource({ source: source.type, draft: event.target.value })} autoFocus />
                    <button className="field-apply" type="submit" disabled={savingField}>Áp dụng</button>
                    <button className="field-cancel" type="button" disabled={savingField} onClick={() => setEditingSource(null)}>Hủy</button>
                  </form>
                ) : source.target ? (
                  <ExternalLink href={source.target}>{shortUrl(source.target)}</ExternalLink>
                ) : (
                  <span className="missing-value">Chưa có — sẽ được enrich</span>
                )}
              </div>
              {editingSource?.source !== source.type && (
                <button
                  className="field-edit-button source-edit-button"
                  type="button"
                  aria-label={`Chỉnh sửa nguồn ${sourceLabel(source.type)}`}
                  disabled={processing || savingField}
                  onClick={() => setEditingSource({ source: source.type, draft: source.target || '' })}
                >
                  <PencilIcon />
                </button>
              )}
              <StatusBadge status={source.status} />
              {source.failureReason && <span className="source-error">{sourceFailureMessage(source.type, source.failureCode, source.failureReason)}</span>}
            </div>
          ))}
        </div>
      </section>

      <FieldGrid title="Liên hệ & mạng xã hội" items={editableItems(contactAndSocialInfo(fields))} />
      <FieldGrid title="Quy mô & phân loại" items={editableItems(scaleAndClassificationInfo(fields, company.additionalFields))} />
      <FieldGrid title="Tài chính" items={editableItems(financialInfo(fields))} />
      <FieldGrid title="Đánh giá AI" items={aiAssessmentInfo(fields, assessment, company.sources)} />
      <FieldGrid title="Bối cảnh (AI tổng hợp)" items={backgroundInfo(fields, assessment, company.sources)} columns={1} />

      <div className="detail-split">
        <section className="card detail-section">
          <h2>Tín hiệu gần đây</h2>
          {company.signals.length ? (
            <div className="signal-list">
              {company.signals.map((signal) => (
                <div className="signal-row" key={signal.id}>
                  <span className="signal-tag">{signal.type}</span>
                  <span className="signal-text">{signal.summary}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="empty-inline">Chưa có — sẽ được thu thập khi enrich.</p>
          )}
        </section>
        <section className="card detail-section">
          <h2>Người liên hệ</h2>
          {company.people.length ? <div className="people-list">{company.people.map((person) => (
            <button type="button" className="person-row" key={person.id} onClick={() => navigate(`/companies/${company.id}/contacts/${person.id}`)}>
              <span className="avatar">{initials(person.name)}</span><span><strong>{person.name}</strong><small>{person.title || 'Chưa có chức danh'}</small></span><span className="chevron">›</span>
            </button>
          ))}</div> : <p className="empty-inline">Chưa có — sẽ được thu thập từ LinkedIn khi enrich.</p>}
        </section>
      </div>
    </>
  )
}

function EnrichmentProgressPanel({ company }: { company: CompanyDetail }) {
  const progress = company.enrichmentProgress
  const steps = progressSteps(company)
  const isAiRetry = progress?.jobType === 'AI_RETRY'
  return (
    <section className="enrichment-progress" aria-live="polite" aria-label="Tiến độ enrichment">
      <strong>{isAiRetry ? 'Đang phân tích lại bằng AI' : 'Đang làm giàu dữ liệu'}</strong>
      <div className="enrichment-steps">
        {steps.map((step) => (
          <div className={`enrichment-step ${step.state}`} key={step.label}>
            <span className="step-marker" aria-hidden="true">
              {step.state === 'completed' ? '✓' : step.state === 'failed' ? '×' : step.state === 'skipped' ? '–' : step.state === 'active' ? '◌' : ''}
            </span>
            <span className="step-copy"><b>{step.label}</b><small>{step.description}</small></span>
          </div>
        ))}
      </div>
    </section>
  )
}

function progressSteps(company: CompanyDetail): Array<{ label: string; description: string; state: ProgressState }> {
  const progress = company.enrichmentProgress
  if (progress?.jobType === 'AI_RETRY') {
    const aiState = analysisProgressState(progress.analysisStatus, progress.jobStatus)
    return [
      { label: 'Không crawl lại website', description: 'giữ nguyên dữ liệu công ty hiện tại', state: 'skipped' },
      { label: 'Không quét lại LinkedIn', description: 'không gọi lại nguồn bên ngoài', state: 'skipped' },
      { label: 'Không cào lại tuyển dụng & tin tức', description: 'không tạo source attempt mới', state: 'skipped' },
      { label: 'Chuẩn bị dữ liệu mới nhất', description: 'bao gồm các chỉnh sửa thủ công đã lưu', state: progress.jobStatus === 'PENDING' ? 'active' : 'completed' },
      { label: 'AI đánh giá cơ hội', description: analysisProgressDescription(progress), state: aiState },
    ]
  }

  const attempts = company.sources.filter((source) => !progress || source.owningJobId === progress.jobId)
  const byType = (type: string) => attempts.find((source) => source.source === type)
  const sourceState = (type: string): ProgressState => mapSourceState(byType(type)?.status)
  const optional = attempts.filter((source) => source.source === 'CAREERS' || source.source === 'NEWS')
  const optionalState = combineSourceStates(optional.map((source) => mapSourceState(source.status)))
  const sourceWorkTerminal = attempts.length > 0 && attempts.every((source) => ['COMPLETED', 'FAILED', 'SKIPPED'].includes(source.status))
  const analysisState = analysisProgressState(progress?.analysisStatus ?? null, progress?.jobStatus ?? company.enrichmentStatus)
  const dataState: ProgressState = progress?.analysisStatus
    ? 'completed'
    : sourceWorkTerminal
      ? progress?.jobStatus === 'FAILED' ? 'failed' : 'active'
      : 'waiting'

  if (progress?.jobStatus === 'PENDING' && attempts.length === 0) {
    return [
      { label: 'Đọc website công ty', description: 'mô tả, ngành, từ khoá', state: 'active' },
      { label: 'Quét LinkedIn', description: 'nhân sự, người liên hệ, bài đăng', state: 'waiting' },
      { label: 'Cào trang tuyển dụng & tin tức', description: 'careers page và báo chí', state: 'waiting' },
      { label: 'Phân tích dữ liệu & công nghệ', description: 'chuẩn hoá dữ liệu đã thu thập', state: 'waiting' },
      { label: 'AI đánh giá cơ hội', description: 'chạy prompt trong Cài đặt', state: 'waiting' },
    ]
  }

  return [
    { label: 'Đọc website công ty', description: 'mô tả, ngành, từ khoá', state: sourceState('WEBSITE') },
    { label: 'Quét LinkedIn', description: 'nhân sự, người liên hệ, bài đăng', state: sourceState('LINKEDIN') },
    { label: 'Cào trang tuyển dụng & tin tức', description: 'careers page và báo chí', state: optional.length ? optionalState : sourceWorkTerminal ? 'skipped' : 'waiting' },
    { label: 'Phân tích dữ liệu & công nghệ', description: 'chuẩn hoá dữ liệu đã thu thập', state: dataState },
    { label: 'AI đánh giá cơ hội', description: analysisProgressDescription(progress), state: analysisState },
  ]
}

function mapSourceState(status?: string): ProgressState {
  return ({ WAITING: 'waiting', CRAWLING: 'active', COMPLETED: 'completed', FAILED: 'failed', SKIPPED: 'skipped' } as Record<string, ProgressState>)[status || ''] || 'waiting'
}

function combineSourceStates(states: ProgressState[]): ProgressState {
  if (states.includes('active')) return 'active'
  if (states.includes('waiting')) return 'waiting'
  if (states.includes('failed')) return 'failed'
  if (states.includes('completed')) return 'completed'
  return 'skipped'
}

function analysisProgressState(status: string | null, jobStatus: string): ProgressState {
  if (status === 'RUNNING') return 'active'
  if (status === 'WAITING') return 'waiting'
  if (status === 'COMPLETED') return 'completed'
  if (status === 'FAILED' && jobStatus === 'ENRICHING') return 'active'
  if (status === 'FAILED' || jobStatus === 'FAILED') return 'failed'
  return jobStatus === 'ENRICHING' ? 'waiting' : jobStatus === 'PENDING' ? 'waiting' : 'completed'
}

function analysisProgressDescription(progress: CompanyDetail['enrichmentProgress']): string {
  if (progress?.analysisStatus === 'FAILED' && progress.jobStatus === 'ENRICHING') {
    return 'lần thử vừa rồi chưa thành công, hệ thống đang tự động thử lại'
  }
  return progress?.jobType === 'AI_RETRY'
    ? 'chạy prompt đang được áp dụng trên dữ liệu mới nhất'
    : 'chạy prompt trong Cài đặt'
}

function isProcessing(company: CompanyDetail): boolean {
  const progress = company.enrichmentProgress
  return progress?.jobStatus === 'PENDING'
    || progress?.jobStatus === 'ENRICHING'
    || progress?.analysisStatus === 'WAITING'
    || progress?.analysisStatus === 'RUNNING'
    || company.enrichmentStatus === 'ENRICHING'
}

function hasEnrichedData(company: CompanyDetail): boolean {
  return company.sources.some((source) => source.status === 'COMPLETED')
}

function PencilIcon() {
  return (
    <svg viewBox="0 0 20 20" width="15" height="15" aria-hidden="true">
      <path d="M4 13.8V16h2.2L14.7 7.5l-2.2-2.2L4 13.8Zm12.4-8L14.2 3.6a1 1 0 0 0-1.4 0l-.9.9 2.2 2.2.9-.9a1 1 0 0 0 1.4 0Z" fill="currentColor" />
    </svg>
  )
}

function editable(
  field: EditableFieldKey,
  label: string,
  rawValue: string | number | string[] | null,
  kind: EditableKind = 'text',
): EditableFieldDefinition {
  return editableWithDisplay(field, label, rawValue, Array.isArray(rawValue) ? join(rawValue) : rawValue, kind)
}

function editableWithDisplay(
  field: EditableFieldKey,
  label: string,
  rawValue: string | number | string[] | null,
  value: string | number | null,
  kind: EditableKind,
): EditableFieldDefinition {
  return { field, label, value, rawValue, kind }
}

function serializeEditableValue(value: string | number | string[] | null): string {
  return Array.isArray(value) ? value.join(', ') : value === null ? '' : String(value)
}

function parseEditableValue(value: string, kind: EditableKind): string | number | string[] | null {
  const trimmed = value.trim()
  if (!trimmed) return null
  if (kind === 'number') return Number(trimmed)
  if (kind === 'list') return [...new Set(trimmed.split(',').map((item) => item.trim()).filter(Boolean))]
  return trimmed
}

function contactAndSocialInfo(f: CanonicalCompanyFields): EditableFieldDefinition[] {
  return [
    editable('website', 'Website', f.website, 'url'), editable('linkedin', 'LinkedIn', f.linkedin, 'url'),
    editable('facebook', 'Facebook', f.facebook, 'url'), editable('twitter', 'Twitter / X', f.twitter, 'url'),
    editable('companyPhone', 'Điện thoại', f.companyPhone), editable('street', 'Địa chỉ', f.street),
    editable('city', 'Thành phố', f.city), editable('state', 'Tỉnh / Bang', f.state), editable('country', 'Quốc gia', f.country),
    editable('postcode', 'Postcode', f.postcode),
  ]
}

function scaleAndClassificationInfo(f: CanonicalCompanyFields, additionalFields: Record<string, unknown>): EditableFieldDefinition[] {
  return [
    editable('industry', 'Ngành', f.industry),
    editableWithDisplay('employeeCount', 'Nhân sự', f.employeeCount, employeeCountValue(f.employeeCount, additionalFields), 'number'),
    editable('foundedYear', 'Năm thành lập', f.foundedYear, 'number'), editable('sicCodes', 'SIC codes', f.sicCodes, 'list'),
    editable('naicsCodes', 'NAICS codes', f.naicsCodes, 'list'), editable('parentCompanyName', 'Công ty mẹ', f.parentCompanyName),
    editable('keywords', 'Từ khoá', f.keywords, 'list'), editable('technologies', 'Công nghệ (phát hiện)', f.technologies, 'list'),
    editableWithDisplay('retailLocations', 'Điểm bán lẻ', f.retailLocations, formatNumber(f.retailLocations), 'number'),
  ]
}

function financialInfo(f: CanonicalCompanyFields): EditableFieldDefinition[] {
  return [
    editableWithDisplay('annualRevenueUsd', 'Doanh thu năm (USD)', f.annualRevenueUsd, formatMoney(f.annualRevenueUsd), 'number'),
    editableWithDisplay('totalFunding', 'Tổng funding', f.totalFunding, formatMoney(f.totalFunding), 'number'),
    editable('latestFundingRound', 'Vòng gần nhất', f.latestFundingRound),
    editableWithDisplay('latestFundingAmount', 'Số tiền vòng gần nhất', f.latestFundingAmount, formatMoney(f.latestFundingAmount), 'number'),
    editableWithDisplay('lastRaisedAt', 'Ngày gọi vốn gần nhất', f.lastRaisedAt, f.lastRaisedAt ? formatDate(f.lastRaisedAt) : null, 'date'),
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
  const citedSources = evidence.evidenceRefs
    .map((reference) => sourceForEvidence(reference, sources))
    .filter((source): source is SourceAttempt => Boolean(source))
  return (
    <details className="evidence-details">
      <summary aria-label={`Kiểm chứng ${label}`}>Kiểm chứng</summary>
      <div className="evidence-panel">
        <div className="evidence-meta">
          <span className={`evidence-status ${evidence.evidenceStatus.toLowerCase()}`}>{evidenceStatusLabel(evidence.evidenceStatus)}</span>
          <span>Độ tin cậy: {Math.round(evidence.confidence * 100)}%</span>
        </div>
        <p>{evidence.reason}</p>
        {citedSources.length > 0 && (
          <ul aria-label="Nguồn dẫn chứng">
            {citedSources.map((source) => (
              <li key={source.id}>
                {source.addressOrIdentifier && /^https?:\/\//i.test(source.addressOrIdentifier)
                  ? <ExternalLink href={source.addressOrIdentifier}>{sourceLabel(source.source)}</ExternalLink>
                  : <span>{sourceLabel(source.source)}</span>}
              </li>
            ))}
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

function sourceRows(company: CompanyDetail) {
  return SOURCE_TYPES.map((type) => {
    const key = type.toLowerCase() as SourceTargetKey
    const target = company.sourceTargets[key]
    const attempt = [...company.sources].reverse().find((item) => (
      item.source === type && sameTarget(item.addressOrIdentifier, target)
    ))
    return {
      type,
      target,
      status: attempt?.status || 'WAITING',
      failureCode: attempt?.failureCode || null,
      failureReason: attempt?.failureReason || null,
    }
  })
}

function retryableSourceTypes(company: CompanyDetail): SourceType[] {
  return SOURCE_TYPES.filter((type) => {
    const target = company.sourceTargets[type.toLowerCase() as SourceTargetKey]
    if (!target) return false
    const latest = [...company.sources].reverse().find((attempt) => attempt.source === type)
    if (!latest) return company.sources.length > 0
    return latest.status === 'FAILED' || !sameTarget(latest.addressOrIdentifier, target)
  })
}

function sameTarget(left: string | null, right: string | null): boolean {
  const normalize = (value: string | null) => value?.trim().replace(/\/$/, '').toLowerCase() || null
  return normalize(left) === normalize(right)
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
function sourceFailureMessage(source: SourceType, code: string | null, detail: string): string {
  if (/\b404\b/.test(detail)) {
    return source === 'LINKEDIN'
      ? 'Trang công ty LinkedIn không tồn tại, đã bị gỡ hoặc không công khai.'
      : 'Trang không tồn tại hoặc đã bị gỡ (HTTP 404).'
  }
  if (code === 'SOURCE_NO_DATA' || /no useful company data|returned no records/i.test(detail)) {
    return source === 'LINKEDIN'
      ? 'Không tìm thấy dữ liệu công ty trên LinkedIn. Trang có thể không tồn tại, đã bị gỡ hoặc không công khai.'
      : 'Trang truy cập được nhưng không có dữ liệu phù hợp để enrich.'
  }
  const translated = ({
    SOURCE_INVALID_INPUT: 'URL nguồn không hợp lệ hoặc trang từ chối yêu cầu.',
    SOURCE_UNAVAILABLE: 'Không thể truy cập nguồn lúc này. Tên miền có thể không tồn tại hoặc dịch vụ đang gián đoạn.',
    SOURCE_TIMEOUT: 'Nguồn phản hồi quá chậm và đã hết thời gian chờ.',
    SOURCE_RATE_LIMITED: 'Nguồn đang giới hạn số lượt truy cập. Vui lòng thử lại sau.',
    SOURCE_AUTH_REQUIRED: 'Nguồn yêu cầu thông tin truy cập hợp lệ.',
    SOURCE_BLOCKED: 'Nguồn đã chặn yêu cầu thu thập dữ liệu.',
    SOURCE_UNSAFE_TARGET: 'URL nguồn không an toàn nên hệ thống đã từ chối truy cập.',
    SOURCE_PARSE_FAILED: 'Đã truy cập nguồn nhưng không thể đọc dữ liệu trả về.',
  } as Record<string, string>)[code || '']
  if (translated) return translated
  return detail
}
function opportunityLabel(value: string): string { return ({ STAFF_AUG: 'Staff augmentation', AI_PLATFORM: 'AI platform', PROJECT_BASED: 'Project-based', SOLUTION_PARTNER: 'Solution partner' } as Record<string, string>)[value] || value }

function employeeCountValue(employeeCount: number | null, additionalFields: Record<string, unknown>): string | null {
  if (employeeCount !== null) return employeeCount.toLocaleString('vi-VN')
  const formatted = additionalFields?.employeeCountFormatted
  return typeof formatted === 'string' && formatted.trim() ? formatted : null
}
