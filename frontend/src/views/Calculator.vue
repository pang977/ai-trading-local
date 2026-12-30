<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../lib/api'
import { formatMoney, formatPrice, formatShares } from '../lib/format'

const emit = defineEmits(['toast', 'log-trade'])

const settings = ref(null)
const market = ref('US')
const accountCapital = ref(10000)
const riskPct = ref(1.0)
const symbol = ref('NVDA')
const entryPrice = ref(100)
const stopLoss = ref(95)
const takeProfit = ref(115)

const result = ref(null)
const error = ref('')
const calculating = ref(false)

const currency = computed(() => (market.value === 'TH' ? 'THB' : 'USD'))

function applyMarketDefault() {
  if (!settings.value) return
  accountCapital.value =
    market.value === 'TH'
      ? settings.value.account_capital_thb
      : settings.value.account_capital_usd
  riskPct.value = settings.value.default_risk_pct
}

async function runCalculation() {
  error.value = ''
  if (!entryPrice.value || !stopLoss.value || !accountCapital.value || !riskPct.value) {
    result.value = null
    return
  }
  calculating.value = true
  try {
    result.value = await api.calculateRisk({
      market: market.value,
      account_capital: Number(accountCapital.value),
      risk_pct: Number(riskPct.value),
      entry_price: Number(entryPrice.value),
      stop_loss: Number(stopLoss.value),
      take_profit: takeProfit.value ? Number(takeProfit.value) : null,
    })
  } catch (err) {
    result.value = null
    error.value = err.message
  } finally {
    calculating.value = false
  }
}

function sendToJournal() {
  if (!result.value) return
  emit('log-trade', {
    symbol: symbol.value || (market.value === 'TH' ? 'NVDA80.BK' : 'NVDA'),
    market: market.value,
    entry_price: result.value.entry_price,
    stop_loss: result.value.stop_loss,
    shares: result.value.position_size,
    strategy_tag: 'Risk Calc',
  })
}

watch(market, () => {
  applyMarketDefault()
  runCalculation()
})

onMounted(async () => {
  try {
    settings.value = await api.getSettings()
    applyMarketDefault()
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  }
  await runCalculation()
})
</script>

<template>
  <div>
    <div class="page-header">
      <div>
        <h1 class="page-title">Deterministic Risk Calculator</h1>
        <p class="page-subtitle">
          Instant position sizing powered by Python (no AI latency). Floors shares downward so risk never exceeds your limit.
        </p>
      </div>
      <div class="seg-group">
        <button class="seg-btn" :class="{ active: market === 'US' }" @click="market = 'US'">US (USD · Fractional)</button>
        <button class="seg-btn" :class="{ active: market === 'TH' }" @click="market = 'TH'">TH DR (THB · Integer)</button>
      </div>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <h2 class="card-title" style="margin-bottom: 14px">Trade Parameters</h2>
        <form class="grid" style="gap: 12px" @submit.prevent="runCalculation">
          <div class="grid grid-2">
            <div class="form-field">
              <label class="form-label">Symbol (optional for Journal handoff)</label>
              <input v-model="symbol" class="input" :placeholder="market === 'TH' ? 'NVDA80' : 'NVDA'" />
            </div>
            <div class="form-field">
              <label class="form-label">Account Capital ({{ currency }})</label>
              <input v-model.number="accountCapital" class="input num" type="number" step="0.01" min="1" required />
            </div>
          </div>

          <div class="grid grid-2">
            <div class="form-field">
              <label class="form-label">Max Risk per Trade (%)</label>
              <input v-model.number="riskPct" class="input num" type="number" step="0.1" min="0.01" max="100" required />
            </div>
            <div class="form-field">
              <label class="form-label">Entry Price ({{ currency }})</label>
              <input v-model.number="entryPrice" class="input num" type="number" step="0.01" min="0.01" required />
            </div>
          </div>

          <div class="grid grid-2">
            <div class="form-field">
              <label class="form-label">Stop Loss ({{ currency }})</label>
              <input v-model.number="stopLoss" class="input num" type="number" step="0.01" min="0.01" required />
            </div>
            <div class="form-field">
              <label class="form-label">Take Profit ({{ currency }}, optional)</label>
              <input v-model.number="takeProfit" class="input num" type="number" step="0.01" min="0.01" />
            </div>
          </div>

          <div v-if="error" class="alert alert-err">{{ error }}</div>

          <button class="btn btn-primary" type="submit" :disabled="calculating">
            {{ calculating ? 'Calculating…' : 'Calculate Position Size' }}
          </button>
        </form>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom: 14px">Sizing Output</h2>

        <div v-if="!result" class="empty-state">
          <h3>Enter valid LONG levels</h3>
          <p>Stop Loss must be strictly below Entry, and Take Profit strictly above Entry.</p>
        </div>

        <template v-else>
          <div class="grid grid-2" style="margin-bottom: 14px">
            <div class="stat-card">
              <div class="stat-label">Recommended Size</div>
              <div class="stat-value num text-accent">
                {{ formatShares(result.position_size, result.market) }}
              </div>
              <div class="stat-meta">
                {{ result.market === 'TH' ? 'whole DR units' : 'shares (max 4 decimals)' }}
              </div>
            </div>
            <div class="stat-card">
              <div class="stat-label">Risk : Reward</div>
              <div class="stat-value num text-green">
                {{ result.risk_reward_ratio ? `1 : ${result.risk_reward_ratio}` : '—' }}
              </div>
              <div class="stat-meta num">
                Potential: {{ formatMoney(result.potential_profit, result.currency, true) }}
              </div>
            </div>
            <div class="stat-card">
              <div class="stat-label">Actual Risk</div>
              <div class="stat-value num text-red" style="font-size: 19px">
                {{ formatMoney(result.actual_risk_amount, result.currency) }}
              </div>
              <div class="stat-meta num">
                Budget: {{ formatMoney(result.target_risk_amount, result.currency) }} ({{ result.risk_pct }}%)
              </div>
            </div>
            <div class="stat-card">
              <div class="stat-label">Position Value</div>
              <div class="stat-value num" style="font-size: 19px">
                {{ formatMoney(result.position_value, result.currency) }}
              </div>
              <div class="stat-meta num">
                Capital Used: {{ result.capital_utilization_pct.toFixed(1) }}%
              </div>
            </div>
          </div>

          <div class="util-bar-wrap" style="margin-bottom: 14px">
            <div
              class="util-bar"
              :style="{ width: Math.min(100, result.capital_utilization_pct) + '%' }"
            ></div>
          </div>

          <div v-if="result.is_capital_limited" class="alert alert-warn" style="margin-bottom: 14px">
            Capital-limited: position size was capped so notional value never exceeds your account capital.
          </div>

          <div class="text-muted num" style="font-size: 12.5px; margin-bottom: 14px">
            Risk per share: {{ formatPrice(result.risk_per_share, 4) }} {{ result.currency }}
          </div>

          <button class="btn btn-success" style="width: 100%" @click="sendToJournal">
            Log This Trade in Journal →
          </button>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.util-bar-wrap {
  height: 8px;
  border-radius: 999px;
  background: var(--bg);
  border: 1px solid var(--border-subtle);
  overflow: hidden;
}

.util-bar {
  height: 100%;
  background: linear-gradient(90deg, #0ea5e9, #22c55e);
  transition: width 0.25s ease;
}
</style>
