import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import { CompanyListPage } from './CompanyListPage'

vi.mock('../lib/api', () => ({
  api: { companies: vi.fn() },
  errorMessage: (error: unknown) => String(error),
}))

describe('CompanyListPage status filter', () => {
  beforeEach(() => {
    vi.mocked(api.companies).mockResolvedValue({
      page: 1,
      pageSize: 25,
      totalItems: 0,
      totalPages: 0,
      items: [],
    })
  })

  it('offers only Pending, Done and Failed enrichment filters', async () => {
    render(<CompanyListPage />)
    await screen.findByText('Chưa có công ty phù hợp')

    const options = screen.getAllByRole('option').map((option) => ({
      label: option.textContent,
      value: (option as HTMLOptionElement).value,
    }))
    expect(options).toEqual([
      { label: 'Tất cả trạng thái', value: '' },
      { label: 'Pending', value: 'PENDING' },
      { label: 'Done', value: 'DONE' },
      { label: 'Failed', value: 'FAILED' },
    ])
  })
})
