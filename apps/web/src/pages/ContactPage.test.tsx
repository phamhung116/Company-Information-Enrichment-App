import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import { ContactPage } from './ContactPage'

afterEach(() => vi.restoreAllMocks())

describe('ContactPage', () => {
  it('shows contact source, title fallback and a non-empty approach hint', async () => {
    const onTitleChange = vi.fn()
    vi.spyOn(api, 'contact').mockResolvedValue({
      id: 'contact-1',
      name: 'Alex Tan',
      title: 'CTO',
      predictedEmail: null,
      emailKind: 'PREDICTED',
      linkedinUrl: null,
      decisionMakingRole: null,
      source: 'LinkedIn',
    })

    render(<ContactPage companyId="company-1" contactId="contact-1" onTitleChange={onTitleChange} />)

    expect(await screen.findByText('Vai trÃ² ra quyáº¿t Ä‘á»‹nh')).toBeInTheDocument()
    expect(screen.getByText('LinkedIn')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Gá»£i Ã½ tiáº¿p cáº­n' })).toBeInTheDocument()
    expect(screen.getByText(/Tiếp cận theo vai trò CTO/)).toBeInTheDocument()
    expect(screen.queryByText('Loáº¡i email')).not.toBeInTheDocument()
    expect(screen.queryByText('PREDICTED')).not.toBeInTheDocument()
    expect(onTitleChange).toHaveBeenCalledWith('Alex Tan')
  })
})
