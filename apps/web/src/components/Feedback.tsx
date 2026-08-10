export function LoadingState({ label = 'Đang tải dữ liệu…' }: { label?: string }) {
  return (
    <div className="state-card" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state-card state-error" role="alert">
      <div>
        <strong>Không thể tải dữ liệu</strong>
        <p>{message}</p>
      </div>
      {onRetry && (
        <button className="button secondary" type="button" onClick={onRetry}>
          Thử lại
        </button>
      )}
    </div>
  )
}

export function InlineError({ message }: { message: string }) {
  return <div className="inline-error" role="alert">{message}</div>
}
