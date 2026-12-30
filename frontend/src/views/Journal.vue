<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../lib/api'
import { formatDateTime, formatMoney, formatPrice, formatShares } from '../lib/format'

const props = defineProps({
  prefill: {
    type: Object,
    default: null,
  },
})

const emit = defineEmits(['toast', 'clear-prefill'])

const trades = ref([])
const stats = ref(null)
const loading = ref(false)
const statusFilter = ref('ALL')
const currencyFilter = ref('ALL')

const showOpenModal = ref(false)
const submitting = ref(false)
const openForm = ref(emptyOpenForm())

const showCloseModal = ref(false)
const closingTrade = ref(null)
const closeForm = ref({
  exit_price: '',
  additional_fees: 0,
  exit_reason: 'Hit TP',
  notes: '',
})

const emotionOptions = ['Plan', 'Calm', 'FOMO', 'Revenge', 'Hesitant', 'Disciplined']
const exitReasons = ['Hit TP', 'Hit SL', 'Trailing Stop', 'Manual Exit', 'Thesis Broken']

function emptyOpenForm() {
  return {
    plan_id: null,
    symbol: '',
    market: 'US',
    entry_price: '',
    shares: '',
    stop_loss: '',
    fees: 0,
    strategy_tag: 'Pullback',
    emotion_tag: 'Plan',
    notes: '',
  }
}

const usdStats = computed(() => stats.value?.by_currency?.USD || null)
const thbStats = computed(() => stats.value?.by_currency?.THB || null)

async function loadData() {
  loading.value = true
  try {
    const [tradeRows, statData] = await Promise.all([
      api.listTrades({ status: statusFilter.value, currency: currencyFilter.value }),
      api.getJournalStats(),
    ])
    trades.value = tradeRows
    stats.value = statData
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    loading.value = false
  }
}

function openNewTradeModal(prefillData = null) {
  if (prefillData) {
    openForm.value = {
      plan_id: prefillData.plan_id ?? null,
      symbol: prefillData.symbol || '',
      market: prefillData.market || 'US',
      entry_price: prefillData.entry_price ?? '',
      shares: prefillData.shares ?? '',
      stop_loss: prefillData.stop_loss ?? '',
      fees: 0,
      strategy_tag: prefillData.strategy_tag || 'AI Plan',
      emotion_tag: 'Plan',
      notes: prefillData.notes || '',
    }
  } else {
    openForm.value = emptyOpenForm()
  }
  showOpenModal.value = true
}

async function handleCreateTrade() {
  submitting.value = true
  try {
    await api.createTrade({
      plan_id: openForm.value.plan_id || null,
      symbol: openForm.value.symbol.trim(),
      market: openForm.value.market,
      side: 'BUY',
      entry_price: Number(openForm.value.entry_price),
      shares: Number(openForm.value.shares),
      stop_loss: openForm.value.stop_loss ? Number(openForm.value.stop_loss) : null,
      fees: Number(openForm.value.fees || 0),
      strategy_tag: openForm.value.strategy_tag.trim() || null,
      emotion_tag: openForm.value.emotion_tag || null,
      notes: openForm.value.notes.trim() || null,
    })
    showOpenModal.value = false
    emit('clear-prefill')
    emit('toast', { type: 'success', message: `Logged ${openForm.value.symbol.toUpperCase()} trade` })
    await loadData()
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    submitting.value = false
  }
}

function startCloseTrade(trade) {
  closingTrade.value = trade
  closeForm.value = {
    exit_price: trade.entry_price,
    additional_fees: 0,
    exit_reason: 'Hit TP',
    notes: trade.notes || '',
  }
  showCloseModal.value = true
}

async function handleCloseTrade() {
  if (!closingTrade.value) return
  submitting.value = true
  try {
    const closed = await api.closeTrade(closingTrade.value.id, {
      exit_price: Number(closeForm.value.exit_price),
      additional_fees: Number(closeForm.value.additional_fees || 0),
      exit_reason: closeForm.value.exit_reason || null,
      notes: closeForm.value.notes.trim() || null,
    })
    showCloseModal.value = false
    closingTrade.value = null
    emit('toast', {
      type: closed.pnl >= 0 ? 'success' : 'warn',
      message: `Closed ${closed.symbol}: ${formatMoney(closed.pnl, closed.currency, true)}`,
    })
    await loadData()
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    submitting.value = false
  }
}

async function handleDeleteTrade(trade) {
  if (!window.confirm(`Delete trade #${trade.id} (${trade.symbol})?`)) return
  try {
    await api.deleteTrade(trade.id)
    emit('toast', { type: 'success', message: `Deleted trade #${trade.id}` })
    await loadData()
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  }
}

watch([statusFilter, currencyFilter], loadData)

watch(
  () => props.prefill,
  (val) => {
    if (val) openNewTradeModal(val)
  },
  { immediate: true },
)

onMounted(loadData)
</script>

<template>
  <div>
    <div class="page-header">
      <div>
        <h1 class="page-title">Trading Journal &amp; Performance</h1>
        <p class="page-subtitle">
          Log executed trades, track R-multiple &amp; psychology tags, and review PnL separated strictly by USD and THB.
        </p>
      </div>
      <button class="btn btn-primary" @click="openNewTradeModal(null)">+ Log Trade</button>
    </div>

    <!-- Summary Cards -->
    <div v-if="stats" class="grid grid-4" style="margin-bottom: 16px">
      <div class="stat-card">
        <div class="stat-label">Overall Win Rate</div>
        <div class="stat-value num text-accent">{{ stats.overall_win_rate_pct.toFixed(1) }}%</div>
        <div class="stat-meta">{{ stats.closed_trades }} closed · {{ stats.open_trades }} open</div>
      </div>

      <div class="stat-card">
        <div class="stat-label">Total PnL (USD)</div>
        <div
          class="stat-value num"
          :class="usdStats.total_pnl > 0 ? 'text-green' : usdStats.total_pnl < 0 ? 'text-red' : ''"
        >
          {{ formatMoney(usdStats.total_pnl, 'USD', true) }}
        </div>
        <div class="stat-meta num">
          {{ usdStats.wins }}W / {{ usdStats.losses }}L ·
          Avg R: {{ usdStats.avg_r !== null ? `${usdStats.avg_r}R` : '—' }} ·
          PF: {{ usdStats.profit_factor ?? '—' }}
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-label">Total PnL (THB)</div>
        <div
          class="stat-value num"
          :class="thbStats.total_pnl > 0 ? 'text-green' : thbStats.total_pnl < 0 ? 'text-red' : ''"
        >
          {{ formatMoney(thbStats.total_pnl, 'THB', true) }}
        </div>
        <div class="stat-meta num">
          {{ thbStats.wins }}W / {{ thbStats.losses }}L ·
          Avg R: {{ thbStats.avg_r !== null ? `${thbStats.avg_r}R` : '—' }} ·
          PF: {{ thbStats.profit_factor ?? '—' }}
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-label">Total Logged</div>
        <div class="stat-value num">{{ stats.total_trades }}</div>
        <div class="stat-meta">Linked plans &amp; manual entries</div>
      </div>
    </div>

    <!-- Emotion Tag Breakdown -->
    <div v-if="stats && stats.by_emotion.length" class="card" style="margin-bottom: 16px">
      <div class="card-header" style="margin-bottom: 10px">
        <h2 class="card-title">Performance by Emotion Tag (Closed Trades)</h2>
      </div>
      <div style="display: flex; flex-wrap: wrap; gap: 10px">
        <div v-for="em in stats.by_emotion" :key="em.emotion_tag" class="emotion-chip">
          <div style="font-weight: 600">{{ em.emotion_tag }}</div>
          <div class="text-dim num" style="font-size: 11.5px">
            {{ em.closed_count }} trades · {{ em.win_rate_pct.toFixed(0) }}% WR
          </div>
          <div class="num" style="font-size: 12px; margin-top: 2px">
            <span v-if="em.pnl_usd !== 0" :class="em.pnl_usd >= 0 ? 'text-green' : 'text-red'">
              {{ formatMoney(em.pnl_usd, 'USD', true) }}
            </span>
            <span v-if="em.pnl_usd !== 0 && em.pnl_thb !== 0" class="text-dim"> · </span>
            <span v-if="em.pnl_thb !== 0" :class="em.pnl_thb >= 0 ? 'text-green' : 'text-red'">
              {{ formatMoney(em.pnl_thb, 'THB', true) }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- Trades Table -->
    <div class="card">
      <div class="card-header">
        <h2 class="card-title">Trade Log ({{ trades.length }})</h2>
        <div style="display: flex; gap: 8px; flex-wrap: wrap">
          <div class="seg-group">
            <button class="seg-btn" :class="{ active: statusFilter === 'ALL' }" @click="statusFilter = 'ALL'">All</button>
            <button class="seg-btn" :class="{ active: statusFilter === 'OPEN' }" @click="statusFilter = 'OPEN'">Open</button>
            <button class="seg-btn" :class="{ active: statusFilter === 'CLOSED' }" @click="statusFilter = 'CLOSED'">Closed</button>
          </div>
          <div class="seg-group">
            <button class="seg-btn" :class="{ active: currencyFilter === 'ALL' }" @click="currencyFilter = 'ALL'">All</button>
            <button class="seg-btn" :class="{ active: currencyFilter === 'USD' }" @click="currencyFilter = 'USD'">USD</button>
            <button class="seg-btn" :class="{ active: currencyFilter === 'THB' }" @click="currencyFilter = 'THB'">THB</button>
          </div>
        </div>
      </div>

      <div v-if="loading" class="empty-state">Loading trades…</div>
      <div v-else-if="trades.length === 0" class="empty-state">
        <h3>No trades logged yet</h3>
        <p>Click <strong>+ Log Trade</strong> or send a setup straight from an AI Plan / Risk Calculator.</p>
      </div>
      <div v-else class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Status</th>
              <th>Entry</th>
              <th>Exit</th>
              <th>Shares</th>
              <th>SL</th>
              <th>PnL</th>
              <th>R</th>
              <th>Tags</th>
              <th>Opened</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in trades" :key="t.id">
              <td>
                <div style="font-weight: 700">{{ t.symbol }}</div>
                <div class="text-dim" style="font-size: 11px">
                  {{ t.currency }}<template v-if="t.plan_id"> · Plan #{{ t.plan_id }}</template>
                </div>
              </td>
              <td>
                <span class="badge" :class="t.status === 'OPEN' ? 'badge-blue' : 'badge-neutral'">
                  {{ t.status }}
                </span>
              </td>
              <td class="num">{{ formatPrice(t.entry_price) }}</td>
              <td class="num">{{ t.exit_price !== null ? formatPrice(t.exit_price) : '—' }}</td>
              <td class="num">{{ formatShares(t.shares, t.market) }}</td>
              <td class="num text-muted">{{ t.stop_loss ? formatPrice(t.stop_loss) : '—' }}</td>
              <td class="num">
                <span
                  v-if="t.pnl !== null"
                  :class="t.pnl > 0 ? 'text-green' : t.pnl < 0 ? 'text-red' : ''"
                  style="font-weight: 600"
                >
                  {{ formatMoney(t.pnl, t.currency, true) }}
                </span>
                <span v-else class="text-dim">—</span>
              </td>
              <td class="num">
                <span
                  v-if="t.r_multiple !== null"
                  :class="t.r_multiple > 0 ? 'text-green' : t.r_multiple < 0 ? 'text-red' : ''"
                >
                  {{ t.r_multiple > 0 ? '+' : '' }}{{ t.r_multiple.toFixed(2) }}R
                </span>
                <span v-else class="text-dim">—</span>
              </td>
              <td>
                <div style="display: flex; gap: 4px; flex-wrap: wrap">
                  <span v-if="t.emotion_tag" class="badge badge-amber">{{ t.emotion_tag }}</span>
                  <span v-if="t.strategy_tag" class="badge badge-neutral">{{ t.strategy_tag }}</span>
                </div>
              </td>
              <td class="text-dim" style="font-size: 11.5px; white-space: nowrap">
                {{ formatDateTime(t.opened_at) }}
              </td>
              <td>
                <div style="display: flex; gap: 6px">
                  <button v-if="t.status === 'OPEN'" class="btn btn-sm btn-success" @click="startCloseTrade(t)">
                    Close
                  </button>
                  <button class="btn btn-sm btn-danger" @click="handleDeleteTrade(t)">✕</button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Open Trade Modal -->
    <div v-if="showOpenModal" class="modal-backdrop" @click.self="showOpenModal = false; emit('clear-prefill')">
      <div class="modal modal-sm">
        <div class="modal-header">
          <h2 style="margin: 0; font-size: 17px">
            Log New Trade (Long)
            <span v-if="openForm.plan_id" class="badge badge-blue" style="margin-left: 6px">
              Plan #{{ openForm.plan_id }}
            </span>
          </h2>
          <button class="btn btn-sm" @click="showOpenModal = false; emit('clear-prefill')">Close</button>
        </div>

        <form class="grid" style="gap: 12px" @submit.prevent="handleCreateTrade">
          <div class="grid grid-2">
            <div class="form-field">
              <label class="form-label">Symbol</label>
              <input v-model="openForm.symbol" class="input" required :placeholder="openForm.market === 'TH' ? 'NVDA80' : 'NVDA'" />
            </div>
            <div class="form-field">
              <label class="form-label">Market</label>
              <select v-model="openForm.market" class="select">
                <option value="US">US (USD)</option>
                <option value="TH">TH DR (.BK)</option>
              </select>
            </div>
          </div>

          <div class="grid grid-3">
            <div class="form-field">
              <label class="form-label">Entry Price</label>
              <input v-model="openForm.entry_price" class="input num" type="number" step="0.0001" min="0.0001" required />
            </div>
            <div class="form-field">
              <label class="form-label">Shares</label>
              <input v-model="openForm.shares" class="input num" type="number" step="0.0001" min="0.0001" required />
            </div>
            <div class="form-field">
              <label class="form-label">Stop Loss</label>
              <input v-model="openForm.stop_loss" class="input num" type="number" step="0.0001" min="0.0001" />
            </div>
          </div>

          <div class="grid grid-3">
            <div class="form-field">
              <label class="form-label">Entry Fees</label>
              <input v-model="openForm.fees" class="input num" type="number" step="0.01" min="0" />
            </div>
            <div class="form-field">
              <label class="form-label">Emotion</label>
              <select v-model="openForm.emotion_tag" class="select">
                <option v-for="em in emotionOptions" :key="em" :value="em">{{ em }}</option>
              </select>
            </div>
            <div class="form-field">
              <label class="form-label">Strategy</label>
              <input v-model="openForm.strategy_tag" class="input" placeholder="Pullback…" />
            </div>
          </div>

          <div class="form-field">
            <label class="form-label">Notes</label>
            <textarea v-model="openForm.notes" class="textarea" placeholder="Why did you enter this trade?"></textarea>
          </div>

          <button class="btn btn-primary" type="submit" :disabled="submitting">
            {{ submitting ? 'Saving…' : 'Save Open Trade' }}
          </button>
        </form>
      </div>
    </div>

    <!-- Close Trade Modal -->
    <div v-if="showCloseModal && closingTrade" class="modal-backdrop" @click.self="showCloseModal = false">
      <div class="modal modal-sm">
        <div class="modal-header">
          <h2 style="margin: 0; font-size: 17px">Close {{ closingTrade.symbol }}</h2>
          <button class="btn btn-sm" @click="showCloseModal = false">Cancel</button>
        </div>

        <form class="grid" style="gap: 12px" @submit.prevent="handleCloseTrade">
          <div class="alert">
            Entry: <strong class="num">{{ formatPrice(closingTrade.entry_price) }}</strong> ·
            Shares: <strong class="num">{{ formatShares(closingTrade.shares, closingTrade.market) }}</strong> ·
            Currency: <strong>{{ closingTrade.currency }}</strong>
          </div>

          <div class="grid grid-2">
            <div class="form-field">
              <label class="form-label">Exit Price</label>
              <input v-model="closeForm.exit_price" class="input num" type="number" step="0.0001" min="0.0001" required />
            </div>
            <div class="form-field">
              <label class="form-label">Exit Fees</label>
              <input v-model="closeForm.additional_fees" class="input num" type="number" step="0.01" min="0" />
            </div>
          </div>

          <div class="form-field">
            <label class="form-label">Exit Reason</label>
            <select v-model="closeForm.exit_reason" class="select">
              <option v-for="r in exitReasons" :key="r" :value="r">{{ r }}</option>
            </select>
          </div>

          <div class="form-field">
            <label class="form-label">Post-trade Review Notes</label>
            <textarea v-model="closeForm.notes" class="textarea" placeholder="What went well or wrong?"></textarea>
          </div>

          <button class="btn btn-success" type="submit" :disabled="submitting">
            {{ submitting ? 'Closing…' : 'Confirm Close & Calculate PnL' }}
          </button>
        </form>
      </div>
    </div>
  </div>
</template>

<style scoped>
.emotion-chip {
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 10px 14px;
  min-width: 145px;
}
</style>
