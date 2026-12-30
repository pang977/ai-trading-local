<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../lib/api'

const emit = defineEmits(['toast', 'health-updated'])

const health = ref(null)
const loading = ref(false)
const saving = ref(false)

const form = ref({
  account_capital_usd: 10000,
  account_capital_thb: 300000,
  default_risk_pct: 1.0,
  cache_ttl_minutes: 15,
})

async function loadAll() {
  loading.value = true
  try {
    const [h, s] = await Promise.all([api.health(), api.getSettings()])
    health.value = h
    form.value = {
      account_capital_usd: s.account_capital_usd,
      account_capital_thb: s.account_capital_thb,
      default_risk_pct: s.default_risk_pct,
      cache_ttl_minutes: s.cache_ttl_minutes,
    }
    emit('health-updated', h)
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    loading.value = false
  }
}

async function handleSave() {
  saving.value = true
  try {
    const updated = await api.updateSettings({
      account_capital_usd: Number(form.value.account_capital_usd),
      account_capital_thb: Number(form.value.account_capital_thb),
      default_risk_pct: Number(form.value.default_risk_pct),
      cache_ttl_minutes: Number(form.value.cache_ttl_minutes),
    })
    form.value = {
      account_capital_usd: updated.account_capital_usd,
      account_capital_thb: updated.account_capital_thb,
      default_risk_pct: updated.default_risk_pct,
      cache_ttl_minutes: updated.cache_ttl_minutes,
    }
    emit('toast', { type: 'success', message: 'Settings saved to local SQLite database' })
  } catch (err) {
    emit('toast', { type: 'error', message: err.message })
  } finally {
    saving.value = false
  }
}

onMounted(loadAll)
</script>

<template>
  <div>
    <div class="page-header">
      <div>
        <h1 class="page-title">Settings &amp; System Status</h1>
        <p class="page-subtitle">
          Configure default portfolio capital for US (USD) and Thai DR (THB), risk budget, and cache TTL.
        </p>
      </div>
      <button class="btn" @click="loadAll">↻ Re-check Status</button>
    </div>

    <div class="grid grid-2">
      <div class="card">
        <h2 class="card-title" style="margin-bottom: 14px">Portfolio Defaults</h2>
        <div v-if="loading" class="empty-state">Loading settings…</div>
        <form v-else class="grid" style="gap: 12px" @submit.prevent="handleSave">
          <div class="form-field">
            <label class="form-label">Default US Portfolio Capital (USD)</label>
            <input v-model.number="form.account_capital_usd" class="input num" type="number" step="100" min="1" required />
          </div>
          <div class="form-field">
            <label class="form-label">Default Thai DR Portfolio Capital (THB)</label>
            <input v-model.number="form.account_capital_thb" class="input num" type="number" step="1000" min="1" required />
          </div>
          <div class="grid grid-2">
            <div class="form-field">
              <label class="form-label">Default Max Risk / Trade (%)</label>
              <input v-model.number="form.default_risk_pct" class="input num" type="number" step="0.1" min="0.01" max="100" required />
            </div>
            <div class="form-field">
              <label class="form-label">Market Cache TTL (minutes)</label>
              <input v-model.number="form.cache_ttl_minutes" class="input num" type="number" step="1" min="1" max="1440" required />
            </div>
          </div>

          <button class="btn btn-primary" type="submit" :disabled="saving">
            {{ saving ? 'Saving…' : 'Save Settings' }}
          </button>
        </form>
      </div>

      <div class="card">
        <h2 class="card-title" style="margin-bottom: 14px">Local System Health</h2>

        <div v-if="health" class="grid" style="gap: 10px">
          <div class="status-row">
            <span>FastAPI Backend</span>
            <span class="badge badge-green">Online · v{{ health.version }}</span>
          </div>
          <div class="status-row">
            <span>SQLite Database</span>
            <span class="badge" :class="health.database_ok ? 'badge-green' : 'badge-red'">
              {{ health.database_ok ? 'Connected (WAL)' : 'Error' }}
            </span>
          </div>
          <div class="status-row">
            <span>Gemini AI Key (BYOK)</span>
            <span class="badge" :class="health.gemini_configured ? 'badge-green' : 'badge-amber'">
              {{ health.gemini_configured ? 'Configured' : 'Missing in .env' }}
            </span>
          </div>
        </div>

        <div v-if="health && !health.gemini_configured" class="alert alert-warn" style="margin-top: 14px">
          <strong>Enable AI Plans (Free Tier):</strong>
          Copy <code>.env.example</code> to <code>.env</code> in the project root, set
          <code>GEMINI_API_KEY=your_key</code>, and restart the FastAPI server. Your key stays strictly on your machine.
        </div>

        <div class="alert" style="margin-top: 14px">
          <strong>Local-first Privacy:</strong> All watchlists, AI plans, and trade logs are stored solely in
          <code>data/app.db</code> on your computer. No cloud backend or subscription required.
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.status-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--bg-surface);
  border: 1px solid var(--border-subtle);
}
</style>
