const STATUS_META: Record<string, { label: string; tone: string }> = {
  PENDING: { label: 'Chưa enrich', tone: 'neutral' },
  ENRICHING: { label: 'Đang enrich...', tone: 'info' },
  DONE: { label: 'Đã enrich', tone: 'success' },
  WAITING: { label: 'Đang chờ', tone: 'neutral' },
  CRAWLING: { label: 'Đang cào', tone: 'info' },
  COMPLETED: { label: 'Hoàn tất', tone: 'success' },
  FAILED: { label: 'Thất bại', tone: 'danger' },
  SKIPPED: { label: 'Bỏ qua', tone: 'neutral' },
  VALID: { label: 'Hợp lệ', tone: 'success' },
  INVALID: { label: 'Có lỗi', tone: 'danger' },
  DUPLICATE: { label: 'Trùng lặp', tone: 'warning' },
  IMPORTED: { label: 'Đã import', tone: 'success' },
}

export function StatusBadge({ status }: { status: string }) {
  const meta = STATUS_META[status] ?? { label: status, tone: 'neutral' }
  return <span className={`badge ${meta.tone}`}>{meta.label}</span>
}
