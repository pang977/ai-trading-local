async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) }
  if (options.body && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json'
  }

  const res = await fetch(path, { ...options, headers })
  if (res.status === 204) {
    return null
  }

  let data = null
  const contentType = res.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    data = await res.json()
  } else {
    const text = await res.text()
    data = text ? { detail: text } : null
  }

  if (!res.ok) {
    const message =
      (data && typeof data.detail === 'string' && data.detail) ||
      (data && Array.isArray(data.detail) && data.detail.map((d) => d.msg).join(', ')) ||
      `Request failed (${res.status})`
    const err = new Error(message)
    err.status = res.status
    throw err
  }

  return data
}

export const api = {
  health: () => request('/api/health'),

  getSettings: () => request('/api/settings'),
  updateSettings: (payload) =>
    request('/api/settings', { method: 'PUT', body: JSON.stringify(payload) }),

  listWatchlist: ({ market, includeMarket = true, refresh = false } = {}) => {
    const params = new URLSearchParams()
    if (market && market !== 'ALL') params.set('market', market)
    if (includeMarket) params.set('include_market', 'true')
    if (refresh) params.set('refresh', 'true')
    return request(`/api/watchlist?${params.toString()}`)
  },
  addWatchlist: (payload, { validateTicker = true } = {}) => {
    const params = new URLSearchParams()
    if (validateTicker) params.set('validate_ticker', 'true')
    return request(`/api/watchlist?${params.toString()}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  deleteWatchlist: (id) => request(`/api/watchlist/${id}`, { method: 'DELETE' }),

  getMarketDetail: (symbol, { market, refresh = false } = {}) => {
    const params = new URLSearchParams()
    if (market) params.set('market', market)
    if (refresh) params.set('refresh', 'true')
    return request(`/api/market/${encodeURIComponent(symbol)}?${params.toString()}`)
  },

  calculateRisk: (payload) =>
    request('/api/risk/calculate', { method: 'POST', body: JSON.stringify(payload) }),

  generatePlan: (payload) =>
    request('/api/plans/generate', { method: 'POST', body: JSON.stringify(payload) }),
  listPlans: ({ symbol, market, limit = 50 } = {}) => {
    const params = new URLSearchParams()
    if (symbol) params.set('symbol', symbol)
    if (market) params.set('market', market)
    params.set('limit', String(limit))
    return request(`/api/plans?${params.toString()}`)
  },
  deletePlan: (id) => request(`/api/plans/${id}`, { method: 'DELETE' }),

  listTrades: ({ status, currency } = {}) => {
    const params = new URLSearchParams()
    if (status && status !== 'ALL') params.set('status', status)
    if (currency && currency !== 'ALL') params.set('currency', currency)
    return request(`/api/trades?${params.toString()}`)
  },
  createTrade: (payload) =>
    request('/api/trades', { method: 'POST', body: JSON.stringify(payload) }),
  closeTrade: (id, payload) =>
    request(`/api/trades/${id}/close`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteTrade: (id) => request(`/api/trades/${id}`, { method: 'DELETE' }),
  getJournalStats: () => request('/api/journal/stats'),
}
