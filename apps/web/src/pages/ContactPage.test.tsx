import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import { ContactPage } from './ContactPage'

afterEach(() => vi.restoreAllMocks())

describe('ContactPage', () => {
  it('matches the prototype contact fields without rendering email kind', async () => {
    const onTitleChange = vi.fn()
    vi.spyOn(api, 'contact').mockResolvedValue({
      id: 'contact-1',
      name: 'Alex Tan',
      title: 'CTO',
      predictedEmail: null,
      emailKind: 'PREDICTED',
      linkedinUrl: null,
      decisionMakingRole: null,
    })

    render(<ContactPage companyId="company-1" contactId="contact-1" onTitleChange={onTitleChange} />)

    expect(await screen.findByText('Vai trò ra quyết định')).toBeInTheDocument()
    expect(screen.getByText('Nguồn')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Gợi ý tiếp cận' })).toBeInTheDocument()
    expect(screen.queryByText('Loại email')).not.toBeInTheDocument()
    expect(screen.queryByText('PREDICTED')).not.toBeInTheDocument()
    expect(onTitleChange).toHaveBeenCalledWith('Alex Tan')
  })
})
