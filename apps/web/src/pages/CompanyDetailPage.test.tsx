import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { CanonicalCompanyFields, CompanyDetail } from '../types'
import { CompanyDetailPage } from './CompanyDetailPage'

afterEach(() => vi.restoreAllMocks())

describe('CompanyDetailPage', () => {
  it('keeps the prototype sections, empty fields and all source rows visible before enrichment', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(companyFixture())
    const startEnrichment = vi.spyOn(api, 'startEnrichment').mockResolvedValue({
      id: 'job-1', companyId: 'company-1', jobType: 'INITIAL', parentJobId: null, status: 'PENDING',
    })
    const onTitleChange = vi.fn()

    render(<CompanyDetailPage companyId="company-1" onTitleChange={onTitleChange} />)

    await screen.findByRole('heading', { name: 'Liên hệ & mạng xã hội' })
    for (const heading of [
      'Nguồn cào dữ liệu',
      'Quy mô & phân loại',
      'Tài chính',
      'Đánh giá AI',
      'Bối cảnh (AI tổng hợp)',
      'Tín hiệu gần đây',
      'Người liên hệ',
    ]) {
      expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument()
    }
    expect(screen.queryByRole('heading', { name: 'Thông tin công ty' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Bối cảnh kinh doanh' })).not.toBeInTheDocument()

    const sourceSection = screen.getByRole('heading', { name: 'Nguồn cào dữ liệu' }).closest('section')
    expect(sourceSection).not.toBeNull()
    const sourceView = within(sourceSection!)
    for (const label of ['Website', 'LinkedIn', 'Tuyển dụng', 'Tin tức']) {
      expect(sourceView.getByText(label)).toBeInTheDocument()
    }
    expect(sourceView.getAllByText('Đang chờ')).toHaveLength(4)
    expect(screen.getAllByText('Chưa có — sẽ được enrich').length).toBeGreaterThan(0)
    expect(screen.queryByText(/^Cập nhật /)).not.toBeInTheDocument()
    expect(onTitleChange).toHaveBeenCalledWith('Acme')

    fireEvent.click(screen.getByRole('button', { name: 'Enrich ngay' }))
    await waitFor(() => expect(startEnrichment).toHaveBeenCalledWith('company-1'))
    expect(await screen.findByRole('region', { name: 'Tiến độ enrichment' })).toBeInTheDocument()
    expect(screen.getByText('Đọc website công ty')).toBeInTheDocument()
  })

  it('shows traceable AI evidence on click without changing the prototype section order', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(enrichedCompanyFixture())

    render(<CompanyDetailPage companyId="company-1" />)

    const evidenceControl = await screen.findByLabelText('Kiểm chứng Fit score')
    fireEvent.click(evidenceControl)

    expect(screen.getByText('Suy luận')).toBeInTheDocument()
    expect(screen.getByText('Độ tin cậy: 80%')).toBeInTheDocument()
    expect(screen.getByText('Quy mô và nhu cầu kỹ thuật phù hợp với prompt.')).toBeInTheDocument()
    const evidenceDetails = evidenceControl.closest('details')
    expect(evidenceDetails).not.toBeNull()
    expect(within(evidenceDetails!).getByRole('link', { name: 'Website' })).toHaveAttribute('href', 'https://acme.example')
  })

  it('shows real queued progress immediately instead of the enrich button', async () => {
    vi.spyOn(api, 'company').mockResolvedValue({
      ...companyFixture(),
      enrichmentProgress: {
        jobId: 'job-queued', jobType: 'INITIAL', jobStatus: 'PENDING', parentJobId: null,
        analysisStatus: null, analysisTrigger: null,
      },
    })

    render(<CompanyDetailPage companyId="company-1" />)

    expect(await screen.findByRole('region', { name: 'Tiến độ enrichment' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Enrich ngay' })).not.toBeInTheDocument()
    const websiteStep = screen.getByText('Đọc website công ty').closest('.enrichment-step')
    expect(websiteStep).toHaveClass('active')
  })

  it('shows automatic AI correction as active until the whole job is terminal', async () => {
    vi.spyOn(api, 'company').mockResolvedValue({
      ...enrichedCompanyFixture(),
      enrichmentStatus: 'ENRICHING',
      enrichmentProgress: {
        jobId: 'job-1', jobType: 'INITIAL', jobStatus: 'ENRICHING', parentJobId: null,
        analysisStatus: 'FAILED', analysisTrigger: 'INITIAL',
      },
    })

    render(<CompanyDetailPage companyId="company-1" />)

    const description = await screen.findByText('lần thử vừa rồi chưa thành công, hệ thống đang tự động thử lại')
    expect(description.closest('.enrichment-step')).toHaveClass('active')
    expect(description.closest('.enrichment-step')).not.toHaveClass('failed')
  })

  it('edits a crawled field with explicit apply and cancel controls', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(enrichedCompanyFixture())
    const update = vi.spyOn(api, 'updateCompany').mockImplementation(async (_id, payload) => ({
      ...enrichedCompanyFixture(),
      canonicalFields: { ...enrichedCompanyFixture().canonicalFields, industry: payload.industry as string },
      manuallyEdited: true,
    }))

    render(<CompanyDetailPage companyId="company-1" />)
    await screen.findByRole('heading', { name: 'Quy mô & phân loại' })
    fireEvent.click(screen.getByRole('button', { name: 'Chỉnh sửa Ngành' }))
    expect(screen.getByRole('button', { name: 'Hủy' })).toBeInTheDocument()
    const input = screen.getByRole('textbox')
    fireEvent.change(input, { target: { value: 'Enterprise AI' } })
    fireEvent.click(screen.getByRole('button', { name: 'Áp dụng' }))

    await waitFor(() => expect(update).toHaveBeenCalledWith('company-1', { industry: 'Enterprise AI' }))
    expect(await screen.findByText('Enterprise AI')).toBeInTheDocument()
  })

  it('queues AI retry for an enriched company and keeps current assessment visible', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(enrichedCompanyFixture())
    const retry = vi.spyOn(api, 'retryCompanyAi').mockResolvedValue({
      id: 'job-retry', companyId: 'company-1', jobType: 'AI_RETRY', parentJobId: 'job-1', status: 'PENDING',
    })

    render(<CompanyDetailPage companyId="company-1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Chạy lại AI' }))

    await waitFor(() => expect(retry).toHaveBeenCalledWith('company-1'))
    expect(screen.getByText('Cơ hội hợp tác')).toBeInTheDocument()
    expect(screen.getByText('Đang phân tích lại bằng AI')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Chạy lại AI' })).not.toBeInTheDocument()
  })

  it('edits a crawl source and can retry enrichment with the saved target', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(enrichedCompanyFixture())
    const update = vi.spyOn(api, 'updateCompany').mockImplementation(async (_id, payload) => ({
      ...enrichedCompanyFixture(),
      sourceTargets: {
        ...enrichedCompanyFixture().sourceTargets,
        careers: payload.sourceTargets?.careers ?? null,
      },
    }))
    const retry = vi.spyOn(api, 'retrySources').mockResolvedValue({
      id: 'job-enrich-retry', companyId: 'company-1', jobType: 'SOURCE_RETRY', parentJobId: 'job-1', status: 'PENDING',
    })

    render(<CompanyDetailPage companyId="company-1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Chỉnh sửa nguồn Tuyển dụng' }))
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'https://acme.example/jobs' } })
    fireEvent.click(screen.getByRole('button', { name: 'Áp dụng' }))

    await waitFor(() => expect(update).toHaveBeenCalledWith('company-1', {
      sourceTargets: { careers: 'https://acme.example/jobs' },
    }))
    fireEvent.click(screen.getByRole('button', { name: 'Retry enrich' }))
    await waitFor(() => expect(retry).toHaveBeenCalledWith('job-1', ['CAREERS']))
  })

  it('explains a missing source page in Vietnamese', async () => {
    vi.spyOn(api, 'company').mockResolvedValue({
      ...enrichedCompanyFixture(),
      sources: [{
        id: 'source-404', source: 'WEBSITE', addressOrIdentifier: 'https://acme.example',
        status: 'FAILED', attemptNumber: 1, usage: 'COLLECTED', owningJobId: 'job-1',
        failureCode: 'SOURCE_INVALID_INPUT', failureReason: 'HTTP 404 client error.',
        observedAt: '2026-08-12T00:00:00Z',
      }],
    })

    render(<CompanyDetailPage companyId="company-1" />)

    expect(await screen.findByText('Trang không tồn tại hoặc đã bị gỡ (HTTP 404).')).toBeInTheDocument()
  })

  it('does not expose internal current-company evidence references', async () => {
    const fixture = enrichedCompanyFixture()
    fixture.opportunityAssessment!.fieldEvidence[0].evidenceRefs = [
      'company-current:19c39273-c306-4cb6-9d6c-a5c113734e8d:2026-08-14T03:27:34+00:00',
    ]
    vi.spyOn(api, 'company').mockResolvedValue(fixture)

    render(<CompanyDetailPage companyId="company-1" />)
    fireEvent.click(await screen.findByLabelText('Kiểm chứng Fit score'))

    expect(screen.queryByText(/company-current:/)).not.toBeInTheDocument()
  })
})

function enrichedCompanyFixture(): CompanyDetail {
  const company = companyFixture()
  return {
    ...company,
    enrichmentStatus: 'DONE',
    sourceTargets: { website: 'https://acme.example', linkedin: null, careers: null, news: null },
    sources: [{
      id: 'source-1', source: 'WEBSITE', addressOrIdentifier: 'https://acme.example',
      status: 'COMPLETED', attemptNumber: 1, usage: 'COLLECTED', owningJobId: 'job-1',
      failureCode: null, failureReason: null, observedAt: '2026-08-12T00:00:00Z',
    }],
    opportunityAssessment: {
      id: 'assessment-1', assessmentVersion: 1, analysisAttemptId: 'analysis-1', fitScore: 80,
      opportunityTypes: ['PROJECT_BASED'], budgetSignal: 'UNKNOWN', companyStage: null,
      techStack: [], bantTimeline: null, budgetEvidence: null, fitNote: null,
      callBrief: 'Trao đổi để xác nhận nhu cầu.', background: {},
      fieldEvidence: [{
        fieldPath: 'fitScore', evidenceStatus: 'INFERRED', confidence: 0.8,
        reason: 'Quy mô và nhu cầu kỹ thuật phù hợp với prompt.',
        evidenceRefs: ['source-attempt:source-1'],
      }],
    },
  }
}

function companyFixture(): CompanyDetail {
  return {
    id: 'company-1',
    canonicalFields: emptyFields(),
    additionalFields: {},
    enrichmentStatus: 'PENDING',
    enrichedAt: null,
    manuallyEdited: false,
    activeAssessmentId: null,
    assessmentVersion: null,
    analysisAttemptId: null,
    createdAt: '2026-08-11T00:00:00Z',
    updatedAt: '2026-08-11T00:00:00Z',
    sourceTargets: { website: null, linkedin: null, careers: null, news: 'https://news.google.com/search?q=Acme' },
    sourceUrls: [],
    sources: [],
    people: [],
    signals: [],
    opportunityAssessment: null,
  }
}

function emptyFields(): CanonicalCompanyFields {
  return {
    name: 'Acme', website: null, linkedin: null, facebook: null, twitter: null,
    companyPhone: null, street: null, city: null, state: null, country: null,
    postcode: null, industry: null, employeeCount: null, foundedYear: null,
    sicCodes: null, naicsCodes: null, keywords: null, technologies: null,
    parentCompanyName: null, retailLocations: null, annualRevenueUsd: null,
    totalFunding: null, latestFundingRound: null, latestFundingAmount: null,
    lastRaisedAt: null, fitScore: null, companyStage: null, budgetSignal: null,
    budgetSignalOrigin: null, potentialFit: null, techStack: null, bantTimeline: null,
    budgetEvidence: null, fitNote: null, bgSummary: null, bgOverview: null,
    bgBusinessModel: null, bgMarketGrowth: null, bgTechTeam: null,
    bgTechLandscape: null, bgPainPoints: null, bgRoadmap: null, bgCallBrief: null,
  }
}

describe('CompanyDetailPage employee count fallback', () => {
  it('falls back to employeeCountFormatted when employeeCount is missing', async () => {
    vi.spyOn(api, 'company').mockResolvedValue({
      ...companyFixture(),
      canonicalFields: {
        ...emptyFields(),
        employeeCount: null,
      },
      additionalFields: {
        employeeCountFormatted: '200-500',
      },
    })

    render(<CompanyDetailPage companyId="company-1" />)

    await screen.findByRole('heading', { name: 'Liên hệ & mạng xã hội' })
    expect(screen.getByText('200-500')).toBeInTheDocument()
  })
})
