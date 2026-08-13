import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { CanonicalCompanyFields, CompanyDetail } from '../types'
import { CompanyDetailPage } from './CompanyDetailPage'

afterEach(() => vi.restoreAllMocks())

describe('CompanyDetailPage', () => {
  it('keeps the prototype sections, empty fields and all source rows visible before enrichment', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(companyFixture())
    const startEnrichment = vi.spyOn(api, 'startEnrichment').mockResolvedValue({})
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
    expect(screen.getAllByText('Chưa có').length).toBeGreaterThan(0)
    expect(screen.queryByText(/^Cập nhật /)).not.toBeInTheDocument()
    expect(onTitleChange).toHaveBeenCalledWith('Acme')

    fireEvent.click(screen.getByRole('button', { name: 'Enrich ngay' }))
    await waitFor(() => expect(startEnrichment).toHaveBeenCalledWith('company-1'))
    expect(await screen.findByText('Đang enrich…')).toBeInTheDocument()
  })

  it('shows traceable AI evidence on click without changing the prototype section order', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(enrichedCompanyFixture())

    render(<CompanyDetailPage companyId="company-1" />)

    const evidenceControl = await screen.findByLabelText('Kiểm chứng Fit score')
    fireEvent.click(evidenceControl)

    expect(screen.getByText('Suy luận')).toBeInTheDocument()
    expect(screen.getByText('Độ tin cậy: 80%')).toBeInTheDocument()
    expect(screen.getByText('Quy mô và nhu cầu kỹ thuật phù hợp với prompt.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Website' })).toHaveAttribute('href', 'https://acme.example')
  })
})

function enrichedCompanyFixture(): CompanyDetail {
  const company = companyFixture()
  return {
    ...company,
    enrichmentStatus: 'DONE',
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
