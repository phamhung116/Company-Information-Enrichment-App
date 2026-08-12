import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import type { PromptConfiguration } from '../types'
import { SettingsPage } from './SettingsPage'

vi.mock('../lib/api', () => ({
  api: {
    opportunityPrompt: vi.fn(),
    updateOpportunityPrompt: vi.fn(),
    resetOpportunityPrompt: vi.fn(),
  },
  errorMessage: (error: unknown) => String(error),
}))

const initialPrompt: PromptConfiguration = {
  id: 'prompt-1',
  version: 1,
  content: 'Prompt mặc định',
  active: true,
  origin: 'SYSTEM_SEED',
  createdAt: '2026-08-11T00:00:00Z',
}

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.opportunityPrompt).mockResolvedValue(initialPrompt)
  })

  it('loads and saves a new prompt version for future enrichment jobs', async () => {
    const user = userEvent.setup()
    vi.mocked(api.updateOpportunityPrompt).mockResolvedValue({
      ...initialPrompt,
      version: 2,
      content: 'Prompt đã chỉnh sửa',
      origin: 'USER_EDIT',
    })

    render(<SettingsPage />)
    const textarea = await screen.findByLabelText('Prompt phân tích cơ hội')
    await user.clear(textarea)
    await user.type(textarea, 'Prompt đã chỉnh sửa')
    await user.click(screen.getByRole('button', { name: 'Lưu' }))

    expect(api.updateOpportunityPrompt).toHaveBeenCalledWith('Prompt đã chỉnh sửa')
    expect(await screen.findByText('Đã lưu prompt')).toBeInTheDocument()
  })

  it('restores the immutable system default through the reset API', async () => {
    const user = userEvent.setup()
    vi.mocked(api.resetOpportunityPrompt).mockResolvedValue({
      ...initialPrompt,
      version: 3,
      origin: 'SYSTEM_RESET_COPY',
    })

    render(<SettingsPage />)
    await screen.findByDisplayValue('Prompt mặc định')
    await user.click(screen.getByRole('button', { name: 'Khôi phục mặc định' }))

    expect(api.resetOpportunityPrompt).toHaveBeenCalledOnce()
    expect(await screen.findByText('Đã khôi phục mặc định')).toBeInTheDocument()
  })
})
