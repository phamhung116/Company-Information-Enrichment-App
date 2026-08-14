import { type ChangeEvent, type DragEvent, useRef, useState } from 'react'
import { InlineError } from '../components/Feedback'
import { StatusBadge } from '../components/StatusBadge'
import { api, errorMessage } from '../lib/api'
import { navigate } from '../lib/navigation'
import type { ImportPreview } from '../types'

export function ImportPage() {
  const inputRef = useRef<HTMLInputElement>(null)
  const [fileName, setFileName] = useState('')
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [selectedRows, setSelectedRows] = useState<Set<number>>(new Set())

  async function upload(file: File | undefined) {
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setError('Vui lòng chọn file CSV.')
      return
    }
    setFileName(file.name)
    setError('')
    setBusy(true)
    try {
      const result = await api.previewImport(file)
      setPreview(result)
      setSelectedRows(new Set(
        result.rows
          .filter((row) => row.classification === 'VALID')
          .map((row) => row.rowNumber),
      ))
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  async function confirm() {
    if (!preview) return
    setBusy(true)
    setError('')
    try {
      setPreview(await api.confirmImport(preview.id, [...selectedRows].sort((a, b) => a - b)))
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setBusy(false)
    }
  }

  async function cancel() {
    if (!preview) return
    setBusy(true)
    try {
      await api.cancelImport(preview.id)
      navigate('/')
    } catch (caught) {
      setError(errorMessage(caught))
      setBusy(false)
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragging(false)
    void upload(event.dataTransfer.files[0])
  }

  function onChange(event: ChangeEvent<HTMLInputElement>) {
    void upload(event.target.files?.[0])
    event.target.value = ''
  }

  const confirmed = preview?.status === 'CONFIRMED'
  const validRowNumbers = preview?.rows
    .filter((row) => row.classification === 'VALID')
    .map((row) => row.rowNumber) ?? []
  const allValidSelected = validRowNumbers.length > 0
    && validRowNumbers.every((rowNumber) => selectedRows.has(rowNumber))

  function toggleRow(rowNumber: number) {
    setSelectedRows((current) => {
      const next = new Set(current)
      if (next.has(rowNumber)) next.delete(rowNumber)
      else next.add(rowNumber)
      return next
    })
  }

  function toggleAllValid() {
    setSelectedRows(allValidSelected ? new Set() : new Set(validRowNumbers))
  }

  return (
    <div className={preview ? 'wide-page' : 'narrow-page import-narrow'}>
      <button className="back-link" type="button" onClick={() => navigate('/')}>← Danh sách công ty</button>
      <div className="page-header compact">
        <div>
          <h1>Import CSV</h1>
          <p>File cần có các cột <strong>name, website, linkedin</strong>. Bạn sẽ xem trước trước khi nhập các dòng hợp lệ.</p>
        </div>
      </div>

      {!preview && (
        <>
          <input ref={inputRef} className="sr-only" type="file" accept=".csv,text/csv" onChange={onChange} />
          <div
            className={`drop-zone ${dragging ? 'dragging' : ''}`}
            role="button"
            tabIndex={0}
            onClick={() => inputRef.current?.click()}
            onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') inputRef.current?.click() }}
            onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <div className="upload-icon" aria-hidden="true">⇧</div>
            <strong>{busy ? 'Đang phân tích file…' : 'Kéo thả file CSV vào đây'}</strong>
            <span>{fileName || 'hoặc bấm để chọn file trên máy'}</span>
          </div>
        </>
      )}

      {error && <InlineError message={error} />}

      {preview && (
        <section className="import-preview">
          <div className="summary-grid" aria-label="Tóm tắt kết quả import">
            <Summary label="Hợp lệ" value={preview.validCount} tone="success" />
            <Summary label="Có lỗi" value={preview.invalidCount} tone="danger" />
            <Summary label="Trùng lặp" value={preview.duplicateCount} tone="warning" />
          </div>
          <div className="card preview-card">
            <div className="preview-heading">
              <div><h2>{confirmed ? 'Kết quả import' : 'Xem trước dữ liệu'}</h2><p>{fileName}</p></div>
              <StatusBadge status={preview.status === 'PREVIEWED' ? 'PENDING' : preview.status === 'CONFIRMED' ? 'COMPLETED' : 'FAILED'} />
            </div>
            <div className="preview-table-wrap">
              <table className="preview-table">
                <thead><tr><th className="preview-selection"><input type="checkbox" aria-label="Chọn tất cả dòng hợp lệ" checked={allValidSelected} disabled={confirmed || validRowNumbers.length === 0} onChange={toggleAllValid} /></th><th>Dòng</th><th>Công ty</th><th>Website</th><th>LinkedIn</th><th>Kết quả</th><th>Thông báo</th></tr></thead>
                <tbody>
                  {preview.rows.map((row) => (
                    <tr key={row.rowNumber}>
                      <td className="preview-selection"><input type="checkbox" aria-label={`Chọn dòng ${row.rowNumber}`} checked={selectedRows.has(row.rowNumber)} disabled={confirmed || row.classification !== 'VALID'} onChange={() => toggleRow(row.rowNumber)} /></td>
                      <td>{row.rowNumber}</td>
                      <td>{displayValue(row.values.name)}</td>
                      <td>{displayValue(row.values.website)}</td>
                      <td>{displayValue(row.values.linkedin)}</td>
                      <td><StatusBadge status={row.classification} /></td>
                      <td className="messages-cell">{row.messages.length ? row.messages.join(' · ') : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="form-actions preview-actions">
              {confirmed ? (
                <button className="button primary" type="button" onClick={() => navigate('/')}>Về danh sách công ty</button>
              ) : (
                <>
                  <button className="button secondary" type="button" disabled={busy} onClick={() => void cancel()}>Huỷ import</button>
                  <button className="button primary" type="button" disabled={busy || selectedRows.size === 0} onClick={() => void confirm()}>
                    {busy ? 'Đang import…' : `Import ${selectedRows.size} dòng đã chọn`}
                  </button>
                </>
              )}
            </div>
          </div>
        </section>
      )}
    </div>
  )
}

function Summary({ label, value, tone }: { label: string; value: number; tone: string }) {
  return <div className={`summary-card ${tone}`}><strong>{value}</strong><span>{label}</span></div>
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}
