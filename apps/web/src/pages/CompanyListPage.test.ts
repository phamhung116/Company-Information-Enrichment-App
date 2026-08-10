import { describe, expect, it } from 'vitest'
import { isHighFitScore } from '../lib/companyPresentation'

describe('isHighFitScore', () => {
  it('highlights scores at or above the prototype threshold regardless of company status', () => {
    expect(isHighFitScore(90)).toBe(true)
    expect(isHighFitScore(85)).toBe(true)
    expect(isHighFitScore(84)).toBe(false)
    expect(isHighFitScore(null)).toBe(false)
  })
})
