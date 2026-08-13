export type EnrichmentStatus = 'PENDING' | 'ENRICHING' | 'DONE' | 'FAILED'

export interface PromptConfiguration {
  id: string
  version: number
  content: string
  active: boolean
  origin: 'SYSTEM_SEED' | 'USER_EDIT' | 'SYSTEM_RESET_COPY'
  createdAt: string
}

export interface User {
  id: string
  email: string
  createdAt: string
}

export interface CanonicalCompanyFields {
  name: string
  website: string | null
  linkedin: string | null
  facebook: string | null
  twitter: string | null
  companyPhone: string | null
  street: string | null
  city: string | null
  state: string | null
  country: string | null
  postcode: string | null
  industry: string | null
  employeeCount: number | null
  foundedYear: number | null
  sicCodes: string[] | null
  naicsCodes: string[] | null
  keywords: string[] | null
  technologies: string[] | null
  parentCompanyName: string | null
  retailLocations: number | null
  annualRevenueUsd: number | null
  totalFunding: number | null
  latestFundingRound: string | null
  latestFundingAmount: number | null
  lastRaisedAt: string | null
  fitScore: number | null
  companyStage: string | null
  budgetSignal: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN' | null
  budgetSignalOrigin: string | null
  potentialFit: string[] | null
  techStack: string[] | null
  bantTimeline: string | null
  budgetEvidence: string | null
  fitNote: string | null
  bgSummary: string | null
  bgOverview: string | null
  bgBusinessModel: string | null
  bgMarketGrowth: string | null
  bgTechTeam: string | null
  bgTechLandscape: string | null
  bgPainPoints: string | null
  bgRoadmap: string | null
  bgCallBrief: string | null
}

export interface CompanySummary {
  id: string
  canonicalFields: CanonicalCompanyFields
  additionalFields: Record<string, unknown>
  enrichmentStatus: EnrichmentStatus
  enrichedAt: string | null
  manuallyEdited: boolean
  activeAssessmentId: string | null
  assessmentVersion: number | null
  analysisAttemptId: string | null
  createdAt: string
  updatedAt: string
}

export interface SourceAttempt {
  id: string
  source: string
  addressOrIdentifier: string | null
  status: string
  attemptNumber: number
  usage: string
  owningJobId: string
  failureCode: string | null
  failureReason: string | null
  observedAt: string | null
}

export interface Contact {
  id: string
  name: string
  title: string | null
  predictedEmail: string | null
  emailKind: string | null
  linkedinUrl: string | null
  decisionMakingRole: string | null
  approachHint: string | null
  approachAnalysisAttemptId: string | null
  source?: string | null
}

export interface Signal {
  id: string
  type: string
  summary: string
  observedAt: string
  sourceUrl?: string | null
}

export interface OpportunityAssessment {
  id: string
  assessmentVersion: number
  analysisAttemptId: string
  fitScore: number
  opportunityTypes: string[]
  budgetSignal: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN'
  companyStage: string | null
  techStack: string[]
  bantTimeline: string | null
  budgetEvidence: string | null
  fitNote: string | null
  callBrief: string | null
  background: Record<string, string | null>
  fieldEvidence: FieldEvidence[]
}

export interface FieldEvidence {
  fieldPath: string
  evidenceStatus: 'VERIFIED' | 'DETECTED' | 'INFERRED' | 'UNKNOWN'
  confidence: number
  reason: string
  evidenceRefs: string[]
}

export interface CompanyDetail extends CompanySummary {
  sourceTargets: SourceTargets
  sourceUrls: string[]
  sources: SourceAttempt[]
  people: Contact[]
  signals: Signal[]
  opportunityAssessment: OpportunityAssessment | null
  canonicalFieldStates?: Record<string, string>
  enrichmentProgress?: EnrichmentProgress | null
}

export interface SourceTargets {
  website: string | null
  linkedin: string | null
  careers: string | null
  news: string | null
}

export interface EnrichmentProgress {
  jobId: string
  jobType: 'INITIAL' | 'SOURCE_RETRY' | 'AI_RETRY'
  jobStatus: EnrichmentStatus
  parentJobId: string | null
  selectedRetrySources?: string[]
  analysisStatus: 'WAITING' | 'RUNNING' | 'COMPLETED' | 'FAILED' | null
  analysisTrigger: string | null
}

export type CompanyUpdatePayload = Partial<Pick<CanonicalCompanyFields,
  | 'name' | 'website' | 'linkedin' | 'facebook' | 'twitter' | 'companyPhone'
  | 'street' | 'city' | 'state' | 'country' | 'postcode' | 'industry'
  | 'employeeCount' | 'foundedYear' | 'sicCodes' | 'naicsCodes' | 'keywords'
  | 'technologies' | 'parentCompanyName' | 'retailLocations' | 'annualRevenueUsd'
  | 'totalFunding' | 'latestFundingRound' | 'latestFundingAmount' | 'lastRaisedAt'
>> & { sourceTargets?: Partial<SourceTargets> }

export interface EnrichmentJob {
  id: string
  companyId: string
  jobType: 'INITIAL' | 'SOURCE_RETRY' | 'AI_RETRY'
  parentJobId: string | null
  selectedRetrySources?: string[]
  status: EnrichmentStatus
}

export interface CompanyPage {
  page: number
  pageSize: number
  totalItems: number
  totalPages: number
  items: CompanySummary[]
}

export type ImportClassification = 'VALID' | 'INVALID' | 'DUPLICATE' | 'IMPORTED'

export interface ImportRow {
  rowNumber: number
  classification: ImportClassification
  values: Record<string, unknown>
  messages: string[]
  existingCompanyId: string | null
}

export interface ImportPreview {
  id: string
  status: 'PREVIEWED' | 'CONFIRMED' | 'CANCELLED'
  validCount: number
  invalidCount: number
  duplicateCount: number
  importedCount: number
  rows: ImportRow[]
}

export interface ApiProblem {
  status: number
  code: string
  title: string
  detail: string
  requestId?: string
  errors?: Array<{ path: string; message: string }>
  existingCompanyId?: string
}
