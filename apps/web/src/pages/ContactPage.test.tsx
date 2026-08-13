import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import { ContactPage } from './ContactPage'

afterEach(() => vi.restoreAllMocks())

describe('ContactPage', () => {
  it('shows the AI-generated contact approach without a hard-coded fallback', async () => {
    const onTitleChange = vi.fn()
    vi.spyOn(api, 'contact').mockResolvedValue({
      id: 'contact-1',
      name: 'Alex Tan',
      title: 'CTO',
      predictedEmail: null,
      emailKind: 'PREDICTED',
      linkedinUrl: null,
      decisionMakingRole: null,
      approachHint: 'Kết nối qua LinkedIn và đề cập nhu cầu mở rộng đội ngũ kỹ thuật.',
      approachAnalysisAttemptId: 'analysis-1',
      source: 'LinkedIn',
    })

    render(<ContactPage companyId="company-1" contactId="contact-1" onTitleChange={onTitleChange} />)

    expect(await screen.findByText('Vai trò ra quyết định')).toBeInTheDocument()
    expect(screen.getAllByText('LinkedIn')).toHaveLength(2)
    expect(screen.getByRole('heading', { name: 'Gợi ý tiếp cận' })).toBeInTheDocument()
    expect(screen.getByText('Kết nối qua LinkedIn và đề cập nhu cầu mở rộng đội ngũ kỹ thuật.')).toBeInTheDocument()
    expect(screen.queryByText(/Tiếp cận theo vai trò CTO/)).not.toBeInTheDocument()
    expect(screen.queryByText('Loại email')).not.toBeInTheDocument()
    expect(screen.queryByText('PREDICTED')).not.toBeInTheDocument()
    expect(onTitleChange).toHaveBeenCalledWith('Alex Tan')
  })
})
