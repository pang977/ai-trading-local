<script setup>
import { onMounted, ref } from 'vue'
import { api } from './lib/api'
import Dashboard from './views/Dashboard.vue'
import Calculator from './views/Calculator.vue'
import Journal from './views/Journal.vue'
import Settings from './views/Settings.vue'

const activeTab = ref('dashboard')
const health = ref(null)
const healthError = ref(false)
const toasts = ref([])
const tradePrefill = ref(null)

let toastId = 0

function pushToast({ type = 'success', message }) {
  const id = ++toastId
  toasts.value.push({ id, type, message })
  window.setTimeout(() => {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }, 4200)
}

function handleLogTrade(payload) {
  tradePrefill.value = { ...payload }
  activeTab.value = 'journal'
}

async function fetchHealth() {
  try {
    health.value = await api.health()
    healthError.value = false
  } catch {
    health.value = null
    healthError.value = true
  }
}

onMounted(fetchHealth)
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="brand">
        <div class="brand-mark">A</div>
        <div>
          <div>AI Trading Local</div>
          <div class="brand-sub">US Equities &amp; Thai DRs (.BK)</div>
        </div>
      </div>

      <nav class="nav-tabs" aria-label="Primary navigation">
        <button class="nav-tab" :class="{ active: activeTab === 'dashboard' }" @click="activeTab = 'dashboard'">
          Dashboard
        </button>
        <button class="nav-tab" :class="{ active: activeTab === 'calculator' }" @click="activeTab = 'calculator'">
          Risk Calculator
        </button>
        <button class="nav-tab" :class="{ active: activeTab === 'journal' }" @click="activeTab = 'journal'">
          Journal
        </button>
        <button class="nav-tab" :class="{ active: activeTab === 'settings' }" @click="activeTab = 'settings'">
          Settings
        </button>
      </nav>

      <div class="status-pills">
        <span class="pill">
          <i class="dot" :class="health ? 'ok' : healthError ? 'err' : ''"></i>
          {{ health ? 'API Ready' : healthError ? 'API Offline' : 'Connecting…' }}
        </span>
        <span v-if="health" class="pill" title="Gemini API Key status">
          <i class="dot" :class="health.gemini_configured ? 'ok' : 'warn'"></i>
          {{ health.gemini_configured ? 'AI Ready' : 'AI Key Missing' }}
        </span>
      </div>
    </header>

    <main class="main-container">
      <Dashboard
        v-if="activeTab === 'dashboard'"
        @toast="pushToast"
        @log-trade="handleLogTrade"
      />
      <Calculator
        v-else-if="activeTab === 'calculator'"
        @toast="pushToast"
        @log-trade="handleLogTrade"
      />
      <Journal
        v-else-if="activeTab === 'journal'"
        :prefill="tradePrefill"
        @toast="pushToast"
        @clear-prefill="tradePrefill = null"
      />
      <Settings
        v-else-if="activeTab === 'settings'"
        @toast="pushToast"
        @health-updated="health = $event; healthError = false"
      />
    </main>

    <footer class="footer-disclaimer">
      For educational, research, and journaling purposes only — not financial advice. All data is stored locally in SQLite.
    </footer>

    <div class="toast-stack" aria-live="polite">
      <div v-for="t in toasts" :key="t.id" class="toast" :class="t.type">
        {{ t.message }}
      </div>
    </div>
  </div>
</template>
