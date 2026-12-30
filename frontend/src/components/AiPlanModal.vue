<script setup>
import {
  formatDateTime,
  formatMoney,
  formatPrice,
  formatShares,
  trendBadgeClass,
} from '../lib/format'

const props = defineProps({
  open: Boolean,
  plan: {
    type: Object,
    default: null,
  },
  history: {
    type: Array,
    default: () => [],
  },
})

const emit = defineEmits(['close', 'select-plan', 'log-trade', 'delete-plan'])
</script>

<template>
  <div v-if="open && plan" class="modal-backdrop" @click.self="emit('close')">
    <div class="modal">
      <div class="modal-header">
        <div>
          <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">
            <h2 style="margin: 0; font-size: 18px">{{ plan.symbol }}</h2>
            <span class="badge badge-blue">{{ plan.market }} · {{ plan.currency }}</span>
            <span v-if="plan.trend_bias" :class="['badge', trendBadgeClass(plan.trend_bias)]">
              {{ plan.trend_bias }}
            </span>
          </div>
          <div class="text-dim" style="font-size: 12px; margin-top: 3px">
            Model: {{ plan.model_name || 'Gemini' }} · {{ formatDateTime(plan.created_at) }}
          </div>
        </div>
        <button class="btn btn-sm" @click="emit('close')">Close</button>
      </div>

      <div class="grid grid-4" style="margin-bottom: 14px">
        <div class="stat-card">
          <div class="stat-label">Entry</div>
          <div class="stat-value num text-accent" style="font-size: 18px">
            {{ formatPrice(plan.entry_price) }}
          </div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Stop Loss</div>
          <div class="stat-value num text-red" style="font-size: 18px">
            {{ formatPrice(plan.stop_loss) }}
          </div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Take Profit</div>
          <div class="stat-value num text-green" style="font-size: 18px">
            {{ formatPrice(plan.take_profit) }}
          </div>
        </div>
        <div class="stat-card">
          <div class="stat-label">R:R / Size</div>
          <div class="stat-value num" style="font-size: 18px">
            {{ plan.risk_reward_ratio ? `${plan.risk_reward_ratio}R` : '—' }}
          </div>
          <div class="stat-meta num">
            {{ plan.position_size !== null ? `${formatShares(plan.position_size, plan.market)} sh` : 'Review levels' }}
          </div>
        </div>
      </div>

      <div class="alert" style="margin-bottom: 14px">
        <strong>Deterministic Sizing Snapshot:</strong>
        Capital {{ formatMoney(plan.account_capital, plan.currency) }} · Risk {{ plan.risk_pct }}% ·
        Recommended Size:
        <strong class="num">
          {{ plan.position_size !== null ? `${formatShares(plan.position_size, plan.market)} shares` : 'N/A' }}
        </strong>
      </div>

      <div class="card" style="background: var(--bg-surface); margin-bottom: 14px">
        <div class="card-title" style="margin-bottom: 8px">AI Research Summary</div>
        <pre class="summary-text">{{ plan.ai_summary }}</pre>
      </div>

      <div v-if="plan.indicator_snapshot" class="snapshot-row">
        <span class="badge badge-neutral num">Close: {{ formatPrice(plan.indicator_snapshot.last_price) }}</span>
        <span class="badge badge-neutral num">EMA20: {{ formatPrice(plan.indicator_snapshot.ema20) }}</span>
        <span class="badge badge-neutral num">EMA50: {{ formatPrice(plan.indicator_snapshot.ema50) }}</span>
        <span class="badge badge-neutral num">RSI14: {{ formatPrice(plan.indicator_snapshot.rsi14) }}</span>
        <span class="badge badge-neutral num">ATR14: {{ formatPrice(plan.indicator_snapshot.atr14) }}</span>
      </div>

      <div style="display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-top: 16px; flex-wrap: wrap">
        <button class="btn btn-danger btn-sm" @click="emit('delete-plan', plan.id)">
          Delete Plan
        </button>
        <button class="btn btn-primary" @click="emit('log-trade', plan)">
          Log as Trade in Journal →
        </button>
      </div>

      <div v-if="history.length > 1" style="margin-top: 18px; border-top: 1px solid var(--border-subtle); padding-top: 12px">
        <div class="form-label" style="margin-bottom: 8px">Previous Plans for {{ plan.symbol }}</div>
        <div style="display: flex; flex-direction: column; gap: 6px">
          <button
            v-for="item in history"
            :key="item.id"
            class="btn btn-sm"
            :class="{ 'btn-primary': item.id === plan.id }"
            style="justify-content: space-between"
            @click="emit('select-plan', item)"
          >
            <span>{{ formatDateTime(item.created_at) }} · {{ item.trend_bias || 'NEUTRAL' }}</span>
            <span class="num">
              Entry {{ formatPrice(item.entry_price) }} / SL {{ formatPrice(item.stop_loss) }}
            </span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.summary-text {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text);
}

.snapshot-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
</style>
