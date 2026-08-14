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
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')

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
    setSelectedIds(new Set())
    setPage(1)
    setSearch(searchInput.trim())
  }

  function toggleCompany(companyId: string) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(companyId)) next.delete(companyId)
      else next.add(companyId)
      return next
    })
  }

  function toggleCurrentPage() {
    if (!data) return
    const currentPageIds = data.items.map((company) => company.id)
    const allSelected = currentPageIds.every((companyId) => selectedIds.has(companyId))
    setSelectedIds(allSelected ? new Set() : new Set(currentPageIds))
  }

  async function confirmDelete() {
    const ids = [...selectedIds]
    setDeleting(true)
    setDeleteError('')
    try {
      await api.deleteCompanies(ids)
      setConfirmingDelete(false)
      setSelectedIds(new Set())
      if (data && data.items.every((company) => ids.includes(company.id)) && page > 1) setPage((value) => value - 1)
      else await load()
    } catch (caught) {
      setDeleteError(errorMessage(caught))
    } finally {
      setDeleting(false)
    }
  }

  const currentPageIds = data?.items.map((company) => company.id) ?? []
  const allCurrentPageSelected = currentPageIds.length > 0
    && currentPageIds.every((companyId) => selectedIds.has(companyId))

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
          <select value={status} onChange={(event) => { setSelectedIds(new Set()); setPage(1); setStatus(event.target.value) }}>
            <option value="">Tất cả trạng thái</option>
            <option value="PENDING">Chưa enrich</option>
            <option value="DONE">Đã enrich</option>
            <option value="FAILED">Thất bại</option>
          </select>
        </label>
      </div>

      {selectedIds.size > 0 && (
        <div className="selection-toolbar" role="status">
          <span>Đã chọn {selectedIds.size} công ty</span>
          <button className="button danger" type="button" onClick={() => { setDeleteError(''); setConfirmingDelete(true) }}>Xóa</button>
        </div>
      )}

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : !data ? <LoadingState /> : data.items.length === 0 ? (
        <div className="card empty-state">
          <div className="empty-icon" aria-hidden="true">⌁</div>
          <h2>Chưa có công ty phù hợp</h2>
          <p>{search || status ? 'Hãy đổi từ khóa hoặc bộ lọc.' : 'Thêm công ty đầu tiên hoặc import danh sách CSV.'}</p>
        </div>
      ) : (
        <div className="card company-table-wrap">
          <table className="company-table">
            <thead><tr><th className="selection-cell"><input type="checkbox" aria-label="Chọn tất cả công ty trên trang" checked={allCurrentPageSelected} onChange={toggleCurrentPage} /></th><th>Công ty</th><th className="industry-cell">Ngành</th><th>Nhân sự</th><th>Trạng thái</th><th className="align-right">Fit score</th></tr></thead>
            <tbody>
              {data.items.map((company) => {
                const fields = company.canonicalFields
                const employeeCountDisplay = employeeCountValue(fields.employeeCount, company.additionalFields)
                return (
                  <tr key={company.id} className={selectedIds.has(company.id) ? 'selected' : ''} tabIndex={0} onClick={() => navigate(`/companies/${company.id}`)} onKeyDown={(event) => { if (event.key === 'Enter' && event.target === event.currentTarget) navigate(`/companies/${company.id}`) }}>
                    <td className="selection-cell" data-label="Chọn" onClick={(event) => event.stopPropagation()}>
                      <input type="checkbox" aria-label={`Chọn ${fields.name}`} checked={selectedIds.has(company.id)} onChange={() => toggleCompany(company.id)} />
                    </td>
                    <td className="company-identity"><strong>{fields.name}</strong><span>{shortUrl(fields.website)}</span></td>
                    <td className="industry-cell" data-label="Ngành">{fields.industry || '—'}</td>
                    <td data-label="Nhân sự">{employeeCountDisplay || '—'}</td>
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

      {confirmingDelete && (
        <div className="modal-backdrop" role="presentation" onKeyDown={(event) => { if (event.key === 'Escape' && !deleting) setConfirmingDelete(false) }} onMouseDown={(event) => { if (event.target === event.currentTarget && !deleting) setConfirmingDelete(false) }}>
          <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-company-title" aria-describedby="delete-company-description">
            <h2 id="delete-company-title">Xóa công ty?</h2>
            <p id="delete-company-description">Bạn có chắc muốn xóa {selectedIds.size} công ty đã chọn? Dữ liệu enrichment liên quan cũng sẽ bị xóa và không thể khôi phục.</p>
            {deleteError && <div className="inline-error" role="alert">{deleteError}</div>}
            <div className="confirm-actions">
              <button className="button secondary" type="button" autoFocus disabled={deleting} onClick={() => setConfirmingDelete(false)}>Hủy</button>
              <button className="button danger" type="button" disabled={deleting} onClick={() => void confirmDelete()}>{deleting ? 'Đang xóa...' : 'Xác nhận'}</button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

function shortUrl(value: string | null): string {
  return value?.replace(/^https?:\/\//, '').replace(/\/$/, '') || 'Chưa có website'
}

function employeeCountValue(employeeCount: number | null, additionalFields: Record<string, unknown>): string | null {
  if (employeeCount !== null) return employeeCount.toLocaleString('vi-VN')
  const formatted = additionalFields.employeeCountFormatted
  return typeof formatted === 'string' && formatted.trim() ? formatted : null
}
