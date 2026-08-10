import { type FormEvent, useCallback, useEffect, useState } from 'react'
import { ErrorState, LoadingState } from '../components/Feedback'
import { StatusBadge } from '../components/StatusBadge'
import { api, errorMessage } from '../lib/api'
import { isHighFitScore } from '../lib/companyPresentation'
import { navigate } from '../lib/navigation'
import type { CompanyPage } from '../types'

export function CompanyListPage() {
  const [data, setData] = useState<CompanyPage | null>(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      setData(await api.companies({ page, search, status }))
    } catch (caught) {
      setError(errorMessage(caught))
    }
  }, [page, search, status])

  useEffect(() => {
    let active = true
    api.companies({ page, search, status })
      .then((result) => { if (active) { setData(result); setError('') } })
      .catch((caught) => { if (active) setError(errorMessage(caught)) })
    return () => { active = false }
  }, [page, search, status])

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    setPage(1)
    setSearch(searchInput.trim())
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Công ty</h1>
          <p>{data ? `${data.totalItems} công ty trong workspace` : 'Dữ liệu công ty dùng chung'}</p>
        </div>
        <div className="header-actions">
          <button className="button secondary" type="button" onClick={() => navigate('/companies/import')}>Import CSV</button>
          <button className="button primary" type="button" onClick={() => navigate('/companies/new')}>+ Thêm công ty</button>
        </div>
      </div>

      <div className="list-toolbar">
        <form className="search-form" onSubmit={submitSearch}>
          <label className="sr-only" htmlFor="company-search">Tìm công ty</label>
          <input id="company-search" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder="Tìm theo tên hoặc website" />
          <button className="button secondary" type="submit">Tìm</button>
        </form>
        <label className="filter-label">
          <span className="sr-only">Lọc trạng thái</span>
          <select value={status} onChange={(event) => { setPage(1); setStatus(event.target.value) }}>
            <option value="">Tất cả trạng thái</option>
            <option value="PENDING">Chưa enrich</option>
            <option value="ENRICHING">Đang enrich</option>
            <option value="DONE">Đã enrich</option>
            <option value="FAILED">Thất bại</option>
          </select>
        </label>
      </div>

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : !data ? <LoadingState /> : data.items.length === 0 ? (
        <div className="card empty-state">
          <div className="empty-icon" aria-hidden="true">⌁</div>
          <h2>Chưa có công ty phù hợp</h2>
          <p>{search || status ? 'Hãy đổi từ khóa hoặc bộ lọc.' : 'Thêm công ty đầu tiên hoặc import danh sách CSV.'}</p>
        </div>
      ) : (
        <div className="card company-table-wrap">
          <table className="company-table">
            <thead><tr><th>Công ty</th><th>Ngành</th><th>Nhân sự</th><th>Trạng thái</th><th className="align-right">Fit score</th></tr></thead>
            <tbody>
              {data.items.map((company) => {
                const fields = company.canonicalFields
                return (
                  <tr key={company.id} tabIndex={0} onClick={() => navigate(`/companies/${company.id}`)} onKeyDown={(event) => { if (event.key === 'Enter') navigate(`/companies/${company.id}`) }}>
                    <td><strong>{fields.name}</strong><span>{shortUrl(fields.website)}</span></td>
                    <td data-label="Ngành">{fields.industry || '—'}</td>
                    <td data-label="Nhân sự">{fields.employeeCount?.toLocaleString('vi-VN') || '—'}</td>
                    <td data-label="Trạng thái"><StatusBadge status={company.enrichmentStatus} /></td>
                    <td data-label="Fit score" className={`align-right fit-score${isHighFitScore(fields.fitScore) ? ' high-fit' : ''}`}>{fields.fitScore ?? '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {data.totalPages > 1 && (
            <div className="pagination">
              <button className="button secondary" type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Trước</button>
              <span>Trang {data.page} / {data.totalPages}</span>
              <button className="button secondary" type="button" disabled={page >= data.totalPages} onClick={() => setPage((value) => value + 1)}>Sau</button>
            </div>
          )}
        </div>
      )}
    </>
  )
}

function shortUrl(value: string | null): string {
  return value?.replace(/^https?:\/\//, '').replace(/\/$/, '') || 'Chưa có website'
}
