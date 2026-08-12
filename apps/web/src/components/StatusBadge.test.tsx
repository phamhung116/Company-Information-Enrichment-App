import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusBadge } from './StatusBadge'

describe('StatusBadge', () => {
  it('renders the four enrichment statuses with approved labels', () => {
    const { rerender } = render(<StatusBadge status="PENDING" />)
    expect(screen.getByText('Chưa enrich')).toBeInTheDocument()
    rerender(<StatusBadge status="ENRICHING" />)
    expect(screen.getByText('Đang enrich...')).toBeInTheDocument()
    rerender(<StatusBadge status="DONE" />)
    expect(screen.getByText('Đã enrich')).toBeInTheDocument()
    rerender(<StatusBadge status="FAILED" />)
    expect(screen.getByText('Thất bại')).toBeInTheDocument()
  })

  it('uses distinct source and overall completion labels', () => {
    const { rerender } = render(<StatusBadge status="COMPLETED" />)
    expect(screen.getByText('Hoàn tất')).toBeInTheDocument()
    rerender(<StatusBadge status="DONE" />)
    expect(screen.getByText('Đã enrich')).toBeInTheDocument()
  })
})
