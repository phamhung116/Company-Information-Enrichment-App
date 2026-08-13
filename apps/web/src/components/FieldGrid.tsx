import type { ReactNode } from 'react'

interface FieldItem {
  label: string
  value: ReactNode
  detail?: ReactNode
}

export function FieldGrid({ title, items, columns = 3 }: { title: string; items: FieldItem[]; columns?: 1 | 2 | 3 }) {
  return (
    <section className="card detail-section">
      <h2>{title}</h2>
      <div className={`field-grid columns-${columns}`}>
        {items.map((item) => (
          <div className="field-item" key={item.label}>
            <div className="field-label">{item.label}</div>
            <div className={item.value === null || item.value === undefined || item.value === '' ? 'field-value missing' : 'field-value'}>
              {item.value === null || item.value === undefined || item.value === '' ? 'Chưa có' : item.value}
            </div>
            {item.detail}
          </div>
        ))}
      </div>
    </section>
  )
}
