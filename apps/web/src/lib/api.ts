import type {
  ApiProblem,
  CompanyDetail,
  CompanyUpdatePayload,
  EnrichmentJob,
  CompanyPage,
  CompanySummary,
  Contact,
  ImportPreview,
  PromptConfiguration,
  User,
} from '../types'

const API_ROOT = '/api/v1'

export class ApiError extends Error {
  readonly problem: ApiProblem

  constructor(problem: ApiProblem) {
    super(problem.detail || 'Không thể hoàn tất yêu cầu.')
    this.name = 'ApiError'
    this.problem = problem
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')

  const response = await fetch(`${API_ROOT}${path}`, {
    ...init,
    headers,
    credentials: 'include',
  })

  if (!response.ok) {
    let problem: ApiProblem
    try {
      problem = (await response.json()) as ApiProblem
    } catch {
      problem = {
        status: response.status,
        code: 'UNEXPECTED_RESPONSE',
        title: 'Unexpected response',
        detail: 'Máy chủ trả về phản hồi không hợp lệ.',
      }
    }
    if (response.status === 401) window.dispatchEvent(new Event('session-expired'))
    throw new ApiError(problem)
  }

  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  me: () => request<User>('/auth/me'),
  login: (email: string, password: string) =>
    request<User>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  register: (email: string, password: string) =>
    request<User>('/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  companies: (params: { page: number; search?: string; status?: string }) => {
    const query = new URLSearchParams({ page: String(params.page), pageSize: '25' })
    if (params.search) query.set('search', params.search)
    if (params.status) query.set('enrichmentStatus', params.status)
    return request<CompanyPage>(`/companies?${query}`)
  },
  company: (id: string) => request<CompanyDetail>(`/companies/${id}`),
  updateCompany: (id: string, payload: CompanyUpdatePayload) => request<CompanyDetail>(`/companies/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  }),
  deleteCompanies: (companyIds: string[]) => request<{ deletedCount: number; deletedCompanyIds: string[] }>('/companies', {
    method: 'DELETE',
    body: JSON.stringify({ companyIds }),
  }),
  startEnrichment: (id: string) => request<EnrichmentJob>(`/companies/${id}/enrichment`, { method: 'POST' }),
  retrySources: (jobId: string, sources: string[]) => request<EnrichmentJob>(`/enrichment-jobs/${jobId}/source-retries`, {
    method: 'POST',
    body: JSON.stringify({ sources }),
  }),
  retryCompanyAi: (id: string) => request<EnrichmentJob>(`/companies/${id}/ai-retries`, { method: 'POST' }),
  contact: (companyId: string, contactId: string) =>
    request<Contact>(`/companies/${companyId}/contacts/${contactId}`),
  createCompany: (payload: { name: string; website?: string; linkedin?: string }) =>
    request<{ company: CompanySummary; enrichmentJob: unknown }>('/companies', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  previewImport: (file: File) => {
    const body = new FormData()
    body.append('file', file)
    return request<ImportPreview>('/imports/preview', { method: 'POST', body })
  },
  getImport: (id: string) => request<ImportPreview>(`/imports/${id}`),
  confirmImport: (id: string, selectedRowNumbers: number[]) => request<ImportPreview>(`/imports/${id}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ selectedRowNumbers }),
  }),
  cancelImport: (id: string) => request<void>(`/imports/${id}/cancel`, { method: 'POST' }),
  opportunityPrompt: () => request<PromptConfiguration>('/settings/opportunity-prompt'),
  updateOpportunityPrompt: (content: string) => request<PromptConfiguration>('/settings/opportunity-prompt', {
    method: 'PUT',
    body: JSON.stringify({ content }),
  }),
  resetOpportunityPrompt: () => request<PromptConfiguration>('/settings/opportunity-prompt/reset', {
    method: 'POST',
  }),
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.problem.errors?.length) return error.problem.errors.map((item) => item.message).join(' ')
    return error.problem.detail
  }
  if (error instanceof Error) return error.message
  return 'Đã có lỗi không xác định.'
}
