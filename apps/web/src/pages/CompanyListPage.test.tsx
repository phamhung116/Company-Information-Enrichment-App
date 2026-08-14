import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { CompanyPage } from '../types'
import { CompanyListPage } from './CompanyListPage'

vi.mock('../lib/api', () => ({
  api: { companies: vi.fn(), deleteCompanies: vi.fn() },
  errorMessage: (error: unknown) => String(error),
}))

const emptyPage: CompanyPage = {
  page: 1,
  pageSize: 25,
  totalItems: 0,
  totalPages: 0,
  items: [],
}

const populatedPage = {
  ...emptyPage,
  totalItems: 2,
  totalPages: 1,
  items: [
    {
      id: 'company-1',
      canonicalFields: {
        name: 'Alpha',
        website: 'https://alpha.example',
        linkedin: null,
        facebook: null,
        twitter: null,
        companyPhone: null,
        street: null,
        city: null,
        state: null,
        country: null,
        postcode: null,
        industry: null,
        employeeCount: null,
        foundedYear: null,
        sicCodes: null,
        naicsCodes: null,
        keywords: null,
        technologies: null,
        parentCompanyName: null,
        retailLocations: null,
        annualRevenueUsd: null,
        totalFunding: null,
        latestFundingRound: null,
        latestFundingAmount: null,
        lastRaisedAt: null,
        fitScore: 91,
        companyStage: null,
        budgetSignal: null,
        budgetSignalOrigin: null,
        potentialFit: null,
        techStack: null,
        bantTimeline: null,
        budgetEvidence: null,
        fitNote: null,
        bgSummary: null,
        bgOverview: null,
        bgBusinessModel: null,
        bgMarketGrowth: null,
        bgTechTeam: null,
        bgTechLandscape: null,
        bgPainPoints: null,
        bgRoadmap: null,
        bgCallBrief: null,
      },
      additionalFields: {},
      enrichmentStatus: 'DONE',
      enrichedAt: null,
      manuallyEdited: false,
      activeAssessmentId: null,
      assessmentVersion: null,
      analysisAttemptId: null,
      createdAt: '2026-08-11T00:00:00Z',
      updatedAt: '2026-08-11T00:00:00Z',
    },
    {
      id: 'company-2',
      canonicalFields: {
        name: 'Beta',
        website: 'https://beta.example',
        linkedin: null,
        facebook: null,
        twitter: null,
        companyPhone: null,
        street: null,
        city: null,
        state: null,
        country: null,
        postcode: null,
        industry: null,
        employeeCount: null,
        foundedYear: null,
        sicCodes: null,
        naicsCodes: null,
        keywords: null,
        technologies: null,
        parentCompanyName: null,
        retailLocations: null,
        annualRevenueUsd: null,
        totalFunding: null,
        latestFundingRound: null,
        latestFundingAmount: null,
        lastRaisedAt: null,
        fitScore: 40,
        companyStage: null,
        budgetSignal: null,
        budgetSignalOrigin: null,
        potentialFit: null,
        techStack: null,
        bantTimeline: null,
        budgetEvidence: null,
        fitNote: null,
        bgSummary: null,
        bgOverview: null,
        bgBusinessModel: null,
        bgMarketGrowth: null,
        bgTechTeam: null,
        bgTechLandscape: null,
        bgPainPoints: null,
        bgRoadmap: null,
        bgCallBrief: null,
      },
      additionalFields: {},
      enrichmentStatus: 'FAILED',
      enrichedAt: null,
      manuallyEdited: false,
      activeAssessmentId: null,
      assessmentVersion: null,
      analysisAttemptId: null,
      createdAt: '2026-08-11T00:00:00Z',
      updatedAt: '2026-08-11T00:00:00Z',
    },
  ],
} as CompanyPage

describe('CompanyListPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.companies).mockResolvedValue(emptyPage)
  })

  it('offers only Pending, Done and Failed enrichment filters', async () => {
    render(<CompanyListPage />)
    await screen.findByText('Chưa có công ty phù hợp')

    const options = screen.getAllByRole('option').map((option) => ({
      label: option.textContent,
      value: (option as HTMLOptionElement).value,
    }))
    expect(options).toEqual([
      { label: 'Tất cả trạng thái', value: '' },
      { label: 'Chưa enrich', value: 'PENDING' },
      { label: 'Đã enrich', value: 'DONE' },
      { label: 'Thất bại', value: 'FAILED' },
    ])
  })

  it('cancels bulk deletion without calling the API', async () => {
    const user = userEvent.setup()
    vi.mocked(api.companies).mockResolvedValue(populatedPage)
    render(<CompanyListPage />)

    await user.click(await screen.findByRole('checkbox', { name: 'Chọn Alpha' }))
    await user.click(screen.getByRole('button', { name: 'Xóa' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Bạn có chắc muốn xóa 1 công ty đã chọn?')

    await user.click(screen.getByRole('button', { name: 'Hủy' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(api.deleteCompanies).not.toHaveBeenCalled()
  })

  it('keeps the website below the company name after adding selection controls', async () => {
    vi.mocked(api.companies).mockResolvedValue(populatedPage)
    render(<CompanyListPage />)

    const name = await screen.findByText('Alpha')
    const website = screen.getByText('alpha.example')
    expect(name.parentElement).toBe(website.parentElement)
    expect(name.parentElement).toHaveClass('company-identity')
    expect(name.tagName).toBe('STRONG')
    expect(website.tagName).toBe('SPAN')
  })

  it('falls back to employeeCountFormatted when employeeCount is missing', async () => {
    vi.mocked(api.companies).mockResolvedValue({
      ...emptyPage,
      totalItems: 1,
      totalPages: 1,
      items: [
          {
            id: 'company-1',
            canonicalFields: {
              name: 'Gamma',
              website: 'https://gamma.example',
              linkedin: null,
              facebook: null,
              twitter: null,
              companyPhone: null,
              street: null,
              city: null,
              state: null,
              country: null,
              postcode: null,
              industry: null,
              employeeCount: null,
              foundedYear: null,
              sicCodes: null,
              naicsCodes: null,
              keywords: null,
              technologies: null,
              parentCompanyName: null,
              retailLocations: null,
              annualRevenueUsd: null,
              totalFunding: null,
              latestFundingRound: null,
              latestFundingAmount: null,
              lastRaisedAt: null,
              fitScore: 10,
              companyStage: null,
              budgetSignal: null,
              budgetSignalOrigin: null,
              potentialFit: null,
              techStack: null,
              bantTimeline: null,
              budgetEvidence: null,
              fitNote: null,
              bgSummary: null,
              bgOverview: null,
              bgBusinessModel: null,
              bgMarketGrowth: null,
              bgTechTeam: null,
              bgTechLandscape: null,
              bgPainPoints: null,
              bgRoadmap: null,
              bgCallBrief: null,
            },
            additionalFields: {
              employeeCountFormatted: '200-500',
            },
            enrichmentStatus: 'DONE',
            enrichedAt: null,
            manuallyEdited: false,
            activeAssessmentId: null,
            assessmentVersion: null,
            analysisAttemptId: null,
            createdAt: '2026-08-11T00:00:00Z',
            updatedAt: '2026-08-11T00:00:00Z',
          },
        ],
      } satisfies CompanyPage)

    render(<CompanyListPage />)

    expect(await screen.findByText('200-500')).toBeInTheDocument()
  })

  it('selects multiple companies and deletes only after confirmation', async () => {
    const user = userEvent.setup()
    vi.mocked(api.companies)
      .mockResolvedValueOnce(populatedPage)
      .mockResolvedValueOnce(emptyPage)
    vi.mocked(api.deleteCompanies).mockResolvedValue({
      deletedCount: 2,
      deletedCompanyIds: ['company-1', 'company-2'],
    })
    render(<CompanyListPage />)

    await user.click(await screen.findByRole('checkbox', { name: 'Chọn tất cả công ty trên trang' }))
    expect(screen.getByText('Đã chọn 2 công ty')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Xóa' }))
    await user.click(screen.getByRole('button', { name: 'Xác nhận' }))

    await waitFor(() => expect(api.deleteCompanies).toHaveBeenCalledWith(['company-1', 'company-2']))
    expect(await screen.findByText('Chưa có công ty phù hợp')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
