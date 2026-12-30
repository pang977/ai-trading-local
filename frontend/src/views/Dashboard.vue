<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../lib/api'
import { formatMoney, formatPct, formatPrice, trendBadgeClass } from '../lib/format'
import PriceChart from '../components/PriceChart.vue'
import AiPlanModal from '../components/AiPlanModal.vue'

const emit = defineEmits(['toast', 'log-trade'])

const watchlist = ref([])
const loading = ref(false)
const refreshing = ref(false)
const marketFilter = ref('ALL')

const newSymbol = ref('')
const newMarket = ref('US')
const newTargetBuy = ref('')
const newNotes = ref('')
const validateTicker = ref(true)
const adding = ref(false)

const selectedItem = ref(null)
const marketDetail = ref(null)
const chartLoading = ref(false)

const planNotes = ref('')
const generatingPlan = ref(false)
const symbolPlans = ref([])
const activePlan = ref(null)
const showPlanModal = ref(false)

const filteredWatchlist = computed(() => {
  if (marketFilter.value === 'ALL') return watchlist.value
  return watchlist.value.filter((i) => i.market === marketFilter.value)
})

const activePlanLevels = computed(() => {
  if (!symbolPlans.value.length) return null
  const latest = symbolPlans.value[0]
  return {
    entry_price: latest.entry_price,
    stop_loss: latest.stop_loss,
    take_profit: latest.take_profit,
  }
})

async function loadWatchlist({ refresh = false } = {}) {
  if (refresh) refreshing.value = true
  else loading.value = true
  try {
    watchlist.value = await api.listWatchlist({ includeMarket: true, refresh })
    if (!selectedItem.value && watchlist.value.length > 0) {
      await selectItem(watchlist.value[0])
    } else if (selectedItem.value) {
      const updated = watchlist.value.find((i) => i.id === selectedItem.value.id)
      if (updated) {
        selectedItem.value = updated
        if (refresh) await loadChartAndPlans(updated)
      }
    }
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

async function loadChartAndPlans(item, { refresh = false } = {}) {
  chartLoading.value = true
  try {
    const [detail, plans] = await Promise.all([
      api.getMarketDetail(item.symbol, { market: item.market, refresh }),
      api.listPlans({ symbol: item.symbol, market: item.market, limit: 15 }),
    ])
    marketDetail.value = detail
    symbolPlans.value = plans
  } catch (err) {
    marketDetail.value = null
    emit('toast', { type: 'error', message: `Chart load failed: ${err.message}` })
  } finally {
    chartLoading.value = false
  }
}

async function selectItem(item) {
  selectedItem.value = item
  await loadChartAndPlans(item)
}

async function handleAddSymbol() {
  if (!newSymbol.value.trim()) return
  adding.value = true
  try {
    const payload = {
      symbol: newSymbol.value.trim(),
      market: newMarket.value,
      target_buy: newTargetBuy.value ? Number(newTargetBuy.value) : null,
      notes: newNotes.value.trim() || null,
    }
    const created = await api.addWatchlist(payload, { validateTicker: validateTicker.value })
    watchlist.value.unshift(created)
    newSymbol.value = ''
    newTargetBuy.value = ''
    newNotes.value = ''
    emit('toast', { type: 'success', message: `Added ${created.symbol} (${created.currency})` })
    await selectItem(created)
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    adding.value = false
  }
}

async function handleDelete(item) {
  if (!window.confirm(`Remove ${item.symbol} from watchlist?`)) return
  try {
    await api.deleteWatchlist(item.id)
    watchlist.value = watchlist.value.filter((i) => i.id !== item.id)
    if (selectedItem.value && selectedItem.value.id === item.id) {
      selectedItem.value = watchlist.value[0] || null
      if (selectedItem.value) await loadChartAndPlans(selectedItem.value)
      else {
        marketDetail.value = null
        symbolPlans.value = []
      }
    }
    emit('toast', { type: 'success', message: `Removed ${item.symbol}` })
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  }
}

async function handleGeneratePlan(item) {
  generatingPlan.value = true
  try {
    const plan = await api.generatePlan({
      symbol: item.symbol,
      market: item.market,
      notes: planNotes.value.trim() || null,
    })
    symbolPlans.value = [plan, ...symbolPlans.value.filter((p) => p.id !== plan.id)]
    activePlan.value = plan
    showPlanModal.value = true
    planNotes.value = ''
    emit('toast', { type: 'success', message: `AI plan generated for ${plan.symbol}` })
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    generatingPlan.value = false
  }
}

function openLatestPlan() {
  if (!symbolPlans.value.length) return
  activePlan.value = symbolPlans.value[0]
  showPlanModal.value = true
}

async function handleDeletePlan(planId) {
  try {
    await api.deletePlan(planId)
    symbolPlans.value = symbolPlans.value.filter((p) => p.id !== planId)
    if (symbolPlans.value.length) activePlan.value = symbolPlans.value[0]
    else {
      activePlan.value = null
      showPlanModal.value = false
    }
    emit('toast', { type: 'success', message: 'Deleted trading plan' })
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  }
}

function forwardLogTrade(plan) {
  showPlanModal.value = false
  emit('log-trade', {
    plan_id: plan.id,
    symbol: plan.symbol,
    market: plan.market,
    entry_price: plan.entry_price,
    stop_loss: plan.stop_loss,
    shares: plan.position_size,
    strategy_tag: 'AI Plan',
    notes: `From Plan #${plan.id} (${plan.trend_bias || 'NEUTRAL'})`,
  })
}

onMounted(() => {
  loadWatchlist()
})
</script>

<template>
  <div>
    <div class="page-header">
      <div>
        <h1 class="page-title">Watchlist &amp; Market Dashboard</h1>
        <p class="page-subtitle">
          Track US equities (USD) and Thai DRs (.BK / THB) with cached technical indicators and Gemini AI trade plans.
        </p>
      </div>
      <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap">
        <div class="seg-group">
          <button class="seg-btn" :class="{ active: marketFilter === 'ALL' }" @click="marketFilter = 'ALL'">All</button>
          <button class="seg-btn" :class="{ active: marketFilter === 'US' }" @click="marketFilter = 'US'">US</button>
          <button class="seg-btn" :class="{ active: marketFilter === 'TH' }" @click="marketFilter = 'TH'">TH (DR)</button>
        </div>
        <button class="btn" :disabled="refreshing" @click="loadWatchlist({ refresh: true })">
          {{ refreshing ? 'Refreshing…' : '↻ Refresh Prices' }}
        </button>
      </div>
    </div>

    <!-- Add Ticker Form -->
    <div class="card" style="margin-bottom: 16px">
      <form class="form-row" @submit.prevent="handleAddSymbol">
        <div class="form-field" style="flex: 1; min-width: 140px">
          <label class="form-label">Ticker Symbol</label>
          <input
            v-model="newSymbol"
            class="input"
            :placeholder="newMarket === 'TH' ? 'e.g. NVDA80 or AAPL01.BK' : 'e.g. NVDA, MSFT, QQQM'"
            required
          />
        </div>
        <div class="form-field" style="width: 130px">
          <label class="form-label">Market</label>
          <select v-model="newMarket" class="select">
            <option value="US">US (USD)</option>
            <option value="TH">TH DR (.BK)</option>
          </select>
        </div>
        <div class="form-field" style="width: 135px">
          <label class="form-label">Target Buy</label>
          <input v-model="newTargetBuy" class="input num" type="number" step="0.01" min="0" placeholder="Optional" />
        </div>
        <div class="form-field" style="flex: 1; min-width: 160px">
          <label class="form-label">Notes</label>
          <input v-model="newNotes" class="input" placeholder="Setup notes…" />
        </div>
        <label class="form-label" style="display: inline-flex; align-items: center; gap: 6px; padding-bottom: 9px; cursor: pointer">
          <input v-model="validateTicker" type="checkbox" />
          Validate
        </label>
        <button class="btn btn-primary" type="submit" :disabled="adding">
          {{ adding ? 'Adding…' : '+ Add Symbol' }}
        </button>
      </form>
    </div>

    <!-- Watchlist Table -->
    <div class="card" style="margin-bottom: 16px">
      <div class="card-header">
        <h2 class="card-title">Watchlist ({{ filteredWatchlist.length }})</h2>
        <span class="text-dim" style="font-size: 12px">Click a row to load chart &amp; indicator detail</span>
      </div>

      <div v-if="loading" class="empty-state">Loading watchlist…</div>
      <div v-else-if="filteredWatchlist.length === 0" class="empty-state">
        <h3>No symbols yet</h3>
        <p>Add a US ticker (like <code>NVDA</code>) or a Thai DR (like <code>NVDA80</code>) above to get started.</p>
      </div>
      <div v-else class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Market</th>
              <th>Last Price</th>
              <th>1D %</th>
              <th>EMA20 / EMA50</th>
              <th>RSI14</th>
              <th>Trend</th>
              <th>Target</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in filteredWatchlist"
              :key="item.id"
              :class="{ selected: selectedItem && selectedItem.id === item.id }"
              style="cursor: pointer"
              @click="selectItem(item)"
            >
              <td>
                <div style="font-weight: 700">{{ item.symbol }}</div>
                <div v-if="item.notes" class="text-dim" style="font-size: 11.5px">{{ item.notes }}</div>
              </td>
              <td>
                <span class="badge" :class="item.market === 'TH' ? 'badge-amber' : 'badge-blue'">
                  {{ item.market }} · {{ item.currency }}
                </span>
              </td>
              <td class="num">
                <span v-if="item.market_snapshot">
                  {{ formatMoney(item.market_snapshot.last_price, item.currency) }}
                </span>
                <span v-else class="text-dim">—</span>
              </td>
              <td class="num">
                <span
                  v-if="item.market_snapshot && item.market_snapshot.change_pct !== null"
                  :class="item.market_snapshot.change_pct >= 0 ? 'text-green' : 'text-red'"
                >
                  {{ formatPct(item.market_snapshot.change_pct) }}
                </span>
                <span v-else class="text-dim">—</span>
              </td>
              <td class="num text-muted">
                <template v-if="item.market_snapshot">
                  {{ formatPrice(item.market_snapshot.indicators.ema20) }} /
                  {{ formatPrice(item.market_snapshot.indicators.ema50) }}
                </template>
                <span v-else>—</span>
              </td>
              <td class="num">
                <template v-if="item.market_snapshot">
                  <span
                    :class="
                      item.market_snapshot.indicators.rsi14 >= 70
                        ? 'text-red'
                        : item.market_snapshot.indicators.rsi14 <= 30
                          ? 'text-green'
                          : ''
                    "
                  >
                    {{ formatPrice(item.market_snapshot.indicators.rsi14) }}
                  </span>
                </template>
                <span v-else>—</span>
              </td>
              <td>
                <div style="display: flex; gap: 4px; align-items: center; flex-wrap: wrap">
                  <span
                    v-if="item.market_snapshot"
                    :class="['badge', trendBadgeClass(item.market_snapshot.trend_bias)]"
                  >
                    {{ item.market_snapshot.trend_bias }}
                  </span>
                  <span v-if="item.market_snapshot && item.market_snapshot.limited_history" class="badge badge-amber">
                    &lt;50d
                  </span>
                  <span v-if="item.market_error" class="badge badge-red" :title="item.market_error">
                    Offline
                  </span>
                </div>
              </td>
              <td class="num text-muted">
                {{ item.target_buy ? formatMoney(item.target_buy, item.currency) : '—' }}
              </td>
              <td @click.stop>
                <div style="display: flex; gap: 6px">
                  <button
                    class="btn btn-sm btn-primary"
                    :disabled="generatingPlan"
                    @click="selectItem(item); handleGeneratePlan(item)"
                  >
                    AI Plan
                  </button>
                  <button class="btn btn-sm btn-danger" @click="handleDelete(item)">✕</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Chart & AI Plan Panel -->
    <div v-if="selectedItem" class="card">
      <div class="card-header">
        <div>
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">
            <h2 class="card-title" style="font-size: 16px">{{ selectedItem.symbol }} — 6M Daily Chart</h2>
            <span v-if="marketDetail" :class="['badge', trendBadgeClass(marketDetail.trend_bias)]">
              {{ marketDetail.trend_bias }}
            </span>
            <span v-if="marketDetail && marketDetail.limited_history" class="badge badge-amber">
              Limited History ({{ marketDetail.bars_count }} bars)
            </span>
            <span v-if="marketDetail && marketDetail.cached" class="badge badge-neutral">Cached</span>
          </div>
          <div v-if="marketDetail" class="text-dim num" style="font-size: 12px; margin-top: 3px">
            RSI14 {{ formatPrice(marketDetail.indicators.rsi14) }} ·
            MACD {{ formatPrice(marketDetail.indicators.macd, 3) }} ·
            ATR14 {{ formatPrice(marketDetail.indicators.atr14) }}
          </div>
        </div>

        <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center">
          <button v-if="symbolPlans.length" class="btn btn-sm" @click="openLatestPlan">
            View Latest Plan ({{ symbolPlans.length }})
          </button>
          <button class="btn btn-sm" @click="loadChartAndPlans(selectedItem, { refresh: true })">
            ↻ Refresh Chart
          </button>
        </div>
      </div>

      <div v-if="chartLoading" class="empty-state">Loading chart data…</div>
      <PriceChart
        v-else-if="marketDetail && marketDetail.candles.length"
        :candles="marketDetail.candles"
        :plan-levels="activePlanLevels"
        :height="360"
      />
      <div v-else class="empty-state">
        No chart candles available right now. Check internet connection or ticker symbol.
      </div>

      <div class="form-row" style="margin-top: 16px; border-top: 1px solid var(--border-subtle); padding-top: 14px">
        <div class="form-field" style="flex: 1; min-width: 240px">
          <label class="form-label">Optional Context / Notes for Gemini AI Plan</label>
          <input
            v-model="planNotes"
            class="input"
            placeholder="e.g. Swing trade 2–4 weeks, waiting for pullback near EMA20"
          />
        </div>
        <button
          class="btn btn-primary"
          :disabled="generatingPlan"
          @click="handleGeneratePlan(selectedItem)"
        >
          {{ generatingPlan ? 'Generating AI Plan…' : `✨ Generate AI Plan for ${selectedItem.symbol}` }}
        </button>
      </div>
    </div>

    <AiPlanModal
      :open="showPlanModal"
      :plan="activePlan"
      :history="symbolPlans"
      @close="showPlanModal = false"
      @select-plan="activePlan = $event"
      @log-trade="forwardLogTrade"
      @delete-plan="handleDeletePlan"
    />
  </div>
</template>
