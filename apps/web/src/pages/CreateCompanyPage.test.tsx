import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import { CreateCompanyPage } from './CreateCompanyPage'

vi.mock('../lib/navigation', () => ({ navigate: vi.fn() }))

afterEach(() => vi.restoreAllMocks())

describe('CreateCompanyPage URL validation', () => {
  it('reports an invalid LinkedIn profile before sending the create request', () => {
    const create = vi.spyOn(api, 'createCompany')
    render(<CreateCompanyPage />)

    fireEvent.change(screen.getByLabelText('Tên công ty *'), { target: { value: 'Acme' } })
    fireEvent.change(screen.getByLabelText('LinkedIn'), {
      target: { value: 'https://linkedin.com/in/someone' },
    })

    expect(screen.getByText(/URL trang công ty LinkedIn/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Thêm & enrich' })).toBeDisabled()
    expect(create).not.toHaveBeenCalled()
  })

  it('rejects a regional LinkedIn company URL', () => {
    render(<CreateCompanyPage />)
    fireEvent.change(screen.getByLabelText('LinkedIn'), {
      target: { value: 'https://vn.linkedin.com/company/vng-group' },
    })

    expect(screen.getByText(/không chấp nhận tên miền vùng/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Thêm & enrich' })).toBeDisabled()
  })
})
