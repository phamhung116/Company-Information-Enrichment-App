import { describe, expect, it } from 'vitest'
import { validateLinkedInCompanyUrl, validateWebsiteUrl } from './urlValidation'

describe('URL validation', () => {
  it('accepts public websites and canonical LinkedIn company pages', () => {
    expect(validateWebsiteUrl('https://example.com/about')).toBeNull()
    expect(validateLinkedInCompanyUrl('https://www.linkedin.com/company/vng-group')).toBeNull()
  })

  it('rejects incomplete, internal, and non-company URLs', () => {
    expect(validateWebsiteUrl('example.com')).toContain('URL đầy đủ')
    expect(validateWebsiteUrl('http://localhost:3000')).toContain('tên miền công khai')
    expect(validateLinkedInCompanyUrl('https://linkedin.com/in/someone')).toContain('trang công ty LinkedIn')
    expect(validateLinkedInCompanyUrl('https://example.com/company/acme')).toContain('linkedin.com')
    expect(validateLinkedInCompanyUrl('https://vn.linkedin.com/company/vng-group')).toContain('tên miền vùng')
  })
})
