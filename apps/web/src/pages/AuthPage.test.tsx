import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AuthPage } from './AuthPage'

vi.mock('../lib/api', () => ({
  api: { login: vi.fn(), register: vi.fn() },
  errorMessage: (error: unknown) => String(error),
}))

describe('AuthPage', () => {
  it('limits the email field to the HiLab internal domain', () => {
    render(<AuthPage onAuthenticated={vi.fn()} />)

    const email = screen.getByRole('textbox', { name: /Email/ })
    expect(email).toHaveAttribute('pattern', String.raw`[^@\s]+@hilab\.asia`)
    expect(email).toHaveAttribute('title', 'Chỉ sử dụng email @hilab.asia')
    expect(screen.getByText('Chỉ sử dụng email nội bộ @hilab.asia')).toBeInTheDocument()
  })
})
