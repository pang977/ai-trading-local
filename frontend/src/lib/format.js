export function formatMoney(value, currency = 'USD', signed = false) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—'
  }
  const num = Number(value)
  const symbol = currency === 'THB' ? '฿' : '$'
  const abs = Math.abs(num).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
  if (num < 0) return `-${symbol}${abs}`
  if (signed && num > 0) return `+${symbol}${abs}`
  return `${symbol}${abs}`
}

export function formatPrice(value, decimals = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—'
  }
  return Number(value).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
}

export function formatShares(value, market = 'US') {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—'
  }
  const num = Number(value)
  if (market === 'TH') {
    return Math.floor(num).toLocaleString('en-US')
  }
  return num.toLocaleString('en-US', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 4,
  })
}

export function formatPct(value, signed = true) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—'
  }
  const num = Number(value)
  const prefix = signed && num > 0 ? '+' : ''
  return `${prefix}${num.toFixed(2)}%`
}

export function formatDateTime(value) {
  if (!value) return '—'
  const dt = new Date(value)
  if (Number.isNaN(dt.getTime())) return String(value).slice(0, 16)
  return dt.toLocaleString('en-GB', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function trendBadgeClass(trend) {
  if (trend === 'BULLISH') return 'badge-green'
  if (trend === 'BEARISH') return 'badge-red'
  return 'badge-neutral'
}
