import { render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { CanonicalCompanyFields, CompanyDetail } from '../types'
import { CompanyDetailPage } from './CompanyDetailPage'

afterEach(() => vi.restoreAllMocks())

describe('CompanyDetailPage', () => {
  it('keeps the prototype sections and all source rows visible before enrichment', async () => {
    vi.spyOn(api, 'company').mockResolvedValue(companyFixture())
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
    expect(sourceView.getByText('Website')).toBeInTheDocument()
    expect(sourceView.getByText('LinkedIn')).toBeInTheDocument()
    expect(sourceView.getByText('Tuyển dụng')).toBeInTheDocument()
    expect(sourceView.getByText('Tin tức')).toBeInTheDocument()
    expect(sourceView.getAllByText('Chưa enrich')).toHaveLength(4)
    expect(screen.getByRole('button', { name: 'Enrich ngay' })).toBeInTheDocument()
    expect(screen.queryByText(/^Cập nhật /)).not.toBeInTheDocument()
    expect(onTitleChange).toHaveBeenCalledWith('Acme')

    await waitFor(() => expect(api.company).toHaveBeenCalledTimes(1))
  })
})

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
