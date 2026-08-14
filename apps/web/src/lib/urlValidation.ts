const DOMAIN_LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i

function privateIpv4(hostname: string): boolean {
  const parts = hostname.split('.').map(Number)
  if (parts.length !== 4 || parts.some((part) => !Number.isInteger(part) || part < 0 || part > 255)) return false
  const [first, second] = parts
  return first === 10
    || first === 127
    || (first === 169 && second === 254)
    || (first === 172 && second >= 16 && second <= 31)
    || (first === 192 && second === 168)
    || first === 0
}

function validIpv4(hostname: string): boolean {
  const parts = hostname.split('.').map(Number)
  return parts.length === 4 && parts.every((part) => Number.isInteger(part) && part >= 0 && part <= 255)
}

function publicHostnameError(hostname: string): string | null {
  const normalized = hostname.toLowerCase().replace(/\.$/, '')
  if (!normalized || normalized === 'localhost' || normalized.includes(':')) {
    return 'URL phải sử dụng tên miền công khai hợp lệ.'
  }
  if (/^\d+(?:\.\d+){3}$/.test(normalized)) {
    if (!validIpv4(normalized)) return 'URL phải sử dụng tên miền công khai hợp lệ.'
    return privateIpv4(normalized) ? 'URL không được trỏ tới địa chỉ mạng nội bộ.' : null
  }
  const labels = normalized.split('.')
  if (labels.length < 2 || labels.some((label) => !DOMAIN_LABEL.test(label))) {
    return 'URL phải sử dụng tên miền công khai hợp lệ.'
  }
  return null
}

function parsePublicHttpUrl(value: string): { url?: URL; error?: string } {
  const trimmed = value.trim()
  if (!trimmed) return {}
  if (/\s/.test(trimmed)) return { error: 'URL không được chứa khoảng trắng.' }
  let url: URL
  try {
    url = new URL(trimmed)
  } catch {
    return { error: 'Hãy nhập URL đầy đủ, ví dụ https://example.com.' }
  }
  if (!['http:', 'https:'].includes(url.protocol)) {
    return { error: 'URL chỉ được sử dụng giao thức http hoặc https.' }
  }
  if (url.username || url.password) {
    return { error: 'URL không được chứa tên đăng nhập hoặc mật khẩu.' }
  }
  const hostnameError = publicHostnameError(url.hostname)
  return hostnameError ? { error: hostnameError } : { url }
}

export function validateWebsiteUrl(value: string): string | null {
  return parsePublicHttpUrl(value).error || null
}

export function validateLinkedInCompanyUrl(value: string): string | null {
  const parsed = parsePublicHttpUrl(value)
  if (parsed.error || !parsed.url) return parsed.error || null
  const hostname = parsed.url.hostname.toLowerCase().replace(/\.$/, '')
  if (!['linkedin.com', 'www.linkedin.com'].includes(hostname)) {
    return 'URL LinkedIn phải thuộc linkedin.com hoặc www.linkedin.com; không chấp nhận tên miền vùng.'
  }
  const parts = parsed.url.pathname.split('/').filter(Boolean)
  if (parts.length < 2 || parts[0].toLowerCase() !== 'company' || !parts[1]) {
    return 'Hãy nhập URL trang công ty LinkedIn dạng https://linkedin.com/company/ten-cong-ty.'
  }
  return null
}

export function validateSourceUrl(source: string, value: string): string | null {
  return source === 'LINKEDIN' ? validateLinkedInCompanyUrl(value) : validateWebsiteUrl(value)
}
