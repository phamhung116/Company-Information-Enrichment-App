import { render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { CanonicalCompanyFields, CompanyDetail } from '../types'
import { CompanyDetailPage } from './CompanyDetailPage'

afterEach(() => vi.restoreAllMocks())

describe('CompanyDetailPage signal cards', () => {
  it('renders signals as compact cards with date and source url', async () => {
    vi.spyOn(api, 'company').mockResolvedValue({
      ...companyFixture(),
      signals: [
        {
          id: 'signal-1',
          type: 'HIRING',
          summary: "Adventus.io's careers page lists open roles and mentions 5 engineering role terms.",
          observedAt: '2026-08-07T00:00:00Z',
          sourceUrl: 'https://adventus.io/careers/',
        },
      ],
    })

    render(<CompanyDetailPage companyId="company-1" />)

    const signalLabel = await screen.findByText('HIRING')
    const card = signalLabel.closest('.signal-card') as HTMLElement | null
    expect(card).not.toBeNull()
    const cardView = within(card!)
    expect(cardView.getByText(/2026/)).toBeInTheDocument()
    expect(cardView.getByText(/Adventus\.io's careers page lists open roles/)).toBeInTheDocument()
    expect(cardView.getByRole('link', { name: 'adventus.io/careers' })).toHaveAttribute(
      'href',
      'https://adventus.io/careers/'
    )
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
