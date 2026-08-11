import type { ReactNode } from 'react'

interface FieldItem {
  label: string
  value: ReactNode
}

export function FieldGrid({ title, items }: { title: string; items: FieldItem[] }) {
  return (
    <section className="card detail-section">
      <h2>{title}</h2>
      <div className="field-grid">
        {items.map((item) => (
          <div className="field-item" key={item.label}>
            <div className="field-label">{item.label}</div>
            <div className={item.value === null || item.value === undefined || item.value === '' ? 'field-value missing' : 'field-value'}>
              {item.value === null || item.value === undefined || item.value === '' ? 'Chưa có' : item.value}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
