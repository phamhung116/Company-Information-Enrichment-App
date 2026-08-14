import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { ImportPreview } from '../types'
import { ImportPage } from './ImportPage'

vi.mock('../lib/api', () => ({
  api: {
    previewImport: vi.fn(),
    confirmImport: vi.fn(),
    cancelImport: vi.fn(),
  },
  errorMessage: (error: unknown) => String(error),
}))

const preview: ImportPreview = {
  id: 'import-1',
  status: 'PREVIEWED',
  validCount: 2,
  invalidCount: 1,
  duplicateCount: 1,
  importedCount: 0,
  rows: [
    { rowNumber: 2, classification: 'VALID', values: { name: 'Alpha' }, messages: [], existingCompanyId: null },
    { rowNumber: 3, classification: 'VALID', values: { name: 'Beta' }, messages: [], existingCompanyId: null },
    { rowNumber: 4, classification: 'INVALID', values: { name: '' }, messages: ['Tên công ty không được để trống.'], existingCompanyId: null },
    { rowNumber: 5, classification: 'DUPLICATE', values: { name: 'Alpha' }, messages: ['Trùng lặp.'], existingCompanyId: 'company-1' },
  ],
}

describe('ImportPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.previewImport).mockResolvedValue(preview)
  })

  it('shows row classifications without an imported-count card', async () => {
    const user = userEvent.setup()
    const { container } = render(<ImportPage />)
    const input = container.querySelector('input[type="file"]') as HTMLInputElement

    await user.upload(input, new File(['name,website,linkedin'], 'companies.csv'))

    expect((await screen.findAllByText('Hợp lệ')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Có lỗi').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Trùng lặp').length).toBeGreaterThan(0)
    expect(screen.queryByText('Đã import')).not.toBeInTheDocument()
  })

  it('selects valid rows by default and imports only rows kept selected', async () => {
    const user = userEvent.setup()
    vi.mocked(api.confirmImport).mockResolvedValue({
      ...preview,
      status: 'CONFIRMED',
      importedCount: 1,
    })
    const { container } = render(<ImportPage />)
    const input = container.querySelector('input[type="file"]') as HTMLInputElement

    await user.upload(input, new File(['name,website,linkedin'], 'companies.csv'))

    expect(await screen.findByRole('checkbox', { name: 'Chọn dòng 2' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Chọn dòng 3' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Chọn dòng 4' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Chọn dòng 5' })).toBeDisabled()

    await user.click(screen.getByRole('checkbox', { name: 'Chọn dòng 3' }))
    await user.click(screen.getByRole('button', { name: 'Import 1 dòng đã chọn' }))

    expect(api.confirmImport).toHaveBeenCalledWith('import-1', [2])
  })
})
