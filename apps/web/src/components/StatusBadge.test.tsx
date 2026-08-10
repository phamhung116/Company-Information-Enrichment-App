import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusBadge } from './StatusBadge'

describe('StatusBadge', () => {
  it('uses distinct source and overall completion labels', () => {
    const { rerender } = render(<StatusBadge status="COMPLETED" />)
    expect(screen.getByText('Hoàn tất')).toBeInTheDocument()
    rerender(<StatusBadge status="DONE" />)
    expect(screen.getByText('Đã enrich')).toBeInTheDocument()
  })

  it('uses the backend enrichment status terminology', () => {
    render(<StatusBadge status="ENRICHING" />)
    expect(screen.getByText('Đang enrich…')).toBeInTheDocument()
  })
})
