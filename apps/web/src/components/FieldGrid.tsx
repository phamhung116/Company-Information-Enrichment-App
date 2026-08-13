import type { ReactNode } from 'react'

interface FieldItem {
  label: string
  value: ReactNode
  detail?: ReactNode
  action?: ReactNode
  editor?: ReactNode
}

export function FieldGrid({ title, items, columns = 3 }: { title: string; items: FieldItem[]; columns?: 1 | 2 | 3 }) {
  return (
    <section className="card detail-section">
      <h2>{title}</h2>
      <div className={`field-grid columns-${columns}`}>
        {items.map((item) => (
          <div className="field-item" key={item.label}>
            <div className="field-label-row">
              <div className="field-label">{item.label}</div>
              {item.action}
            </div>
            {item.editor ?? (
              <div className={item.value === null || item.value === undefined || item.value === '' ? 'field-value missing' : 'field-value'}>
                {item.value === null || item.value === undefined || item.value === '' ? 'Chưa có — sẽ được enrich' : item.value}
              </div>
            )}
            {!item.editor && item.detail}
          </div>
        ))}
      </div>
    </section>
  )
}
