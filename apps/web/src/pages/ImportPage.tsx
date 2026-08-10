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
      setPreview(await api.previewImport(file))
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
      setPreview(await api.confirmImport(preview.id))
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
            <Summary label="Đã import" value={preview.importedCount} tone="info" />
          </div>
          <div className="card preview-card">
            <div className="preview-heading">
              <div><h2>{confirmed ? 'Kết quả import' : 'Xem trước dữ liệu'}</h2><p>{fileName}</p></div>
              <StatusBadge status={preview.status === 'PREVIEWED' ? 'PENDING' : preview.status === 'CONFIRMED' ? 'COMPLETED' : 'FAILED'} />
            </div>
            <div className="preview-table-wrap">
              <table className="preview-table">
                <thead><tr><th>Dòng</th><th>Công ty</th><th>Website</th><th>LinkedIn</th><th>Kết quả</th><th>Thông báo</th></tr></thead>
                <tbody>
                  {preview.rows.map((row) => (
                    <tr key={row.rowNumber}>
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
                  <button className="button primary" type="button" disabled={busy || preview.validCount === 0} onClick={() => void confirm()}>
                    {busy ? 'Đang import…' : `Import ${preview.validCount} dòng hợp lệ`}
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
