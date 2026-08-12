import { describe, expect, it } from 'vitest'
import { isHighFitScore } from './companyPresentation'

describe('isHighFitScore', () => {
  it('uses the prototype threshold of 85', () => {
    expect(isHighFitScore(90)).toBe(true)
    expect(isHighFitScore(85)).toBe(true)
    expect(isHighFitScore(84)).toBe(false)
    expect(isHighFitScore(null)).toBe(false)
  })
})
