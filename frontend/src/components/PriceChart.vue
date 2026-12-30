<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { createChart, LineStyle } from 'lightweight-charts'

const props = defineProps({
  candles: {
    type: Array,
    default: () => [],
  },
  planLevels: {
    type: Object,
    default: null, // { entry_price, stop_loss, take_profit }
  },
  height: {
    type: Number,
    default: 360,
  },
})

const chartContainer = ref(null)
let chart = null
let candleSeries = null
let ema20Series = null
let ema50Series = null
let priceLines = []
let resizeObserver = null

function clearPriceLines() {
  if (!candleSeries) return
  for (const line of priceLines) {
    candleSeries.removePriceLine(line)
  }
  priceLines = []
}

function syncPriceLines() {
  clearPriceLines()
  if (!candleSeries || !props.planLevels) return

  const defs = [
    { key: 'entry_price', title: 'ENTRY', color: '#38bdf8' },
    { key: 'stop_loss', title: 'SL', color: '#f43f5e' },
    { key: 'take_profit', title: 'TP', color: '#22c55e' },
  ]
  for (const def of defs) {
    const val = Number(props.planLevels[def.key])
    if (!Number.isFinite(val) || val <= 0) continue
    priceLines.push(
      candleSeries.createPriceLine({
        price: val,
        color: def.color,
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: def.title,
      }),
    )
  }
}

function syncData() {
  if (!chart || !candleSeries) return
  const rows = props.candles || []

  candleSeries.setData(
    rows.map((c) => ({
      time: c.time,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    })),
  )

  ema20Series.setData(
    rows
      .filter((c) => c.ema20 !== null && c.ema20 !== undefined)
      .map((c) => ({ time: c.time, value: c.ema20 })),
  )

  ema50Series.setData(
    rows
      .filter((c) => c.ema50 !== null && c.ema50 !== undefined)
      .map((c) => ({ time: c.time, value: c.ema50 })),
  )

  syncPriceLines()
  chart.timeScale().fitContent()
}

onMounted(() => {
  if (!chartContainer.value) return
  chart = createChart(chartContainer.value, {
    width: chartContainer.value.clientWidth || 640,
    height: props.height,
    layout: {
      background: { color: '#0d1320' },
      textColor: '#93a4bd',
      fontSize: 11,
    },
    grid: {
      vertLines: { color: 'rgba(36, 50, 73, 0.45)' },
      horzLines: { color: 'rgba(36, 50, 73, 0.45)' },
    },
    crosshair: {
      vertLine: { color: 'rgba(56, 189, 248, 0.35)' },
      horzLine: { color: 'rgba(56, 189, 248, 0.35)' },
    },
    rightPriceScale: {
      borderColor: '#243249',
    },
    timeScale: {
      borderColor: '#243249',
      timeVisible: false,
    },
  })

  candleSeries = chart.addCandlestickSeries({
    upColor: '#22c55e',
    downColor: '#f43f5e',
    borderVisible: false,
    wickUpColor: '#22c55e',
    wickDownColor: '#f43f5e',
  })

  ema20Series = chart.addLineSeries({
    color: '#38bdf8',
    lineWidth: 2,
    priceLineVisible: false,
    lastValueVisible: false,
  })

  ema50Series = chart.addLineSeries({
    color: '#f59e0b',
    lineWidth: 2,
    priceLineVisible: false,
    lastValueVisible: false,
  })

  syncData()

  resizeObserver = new ResizeObserver((entries) => {
    for (const entry of entries) {
      if (chart && entry.contentRect.width > 0) {
        chart.applyOptions({ width: Math.floor(entry.contentRect.width) })
      }
    }
  })
  resizeObserver.observe(chartContainer.value)
})

watch(() => props.candles, syncData, { deep: true })
watch(() => props.planLevels, syncPriceLines, { deep: true })

onBeforeUnmount(() => {
  if (resizeObserver) resizeObserver.disconnect()
  if (chart) chart.remove()
  chart = null
})
</script>

<template>
  <div>
    <div ref="chartContainer" class="chart-host" :style="{ height: height + 'px' }"></div>
    <div class="chart-legend">
      <span class="legend-item"><i style="background: #38bdf8"></i> EMA 20</span>
      <span class="legend-item"><i style="background: #f59e0b"></i> EMA 50</span>
      <template v-if="planLevels">
        <span class="legend-item"><i style="background: #38bdf8; opacity: 0.7"></i> Entry</span>
        <span class="legend-item"><i style="background: #f43f5e"></i> Stop Loss</span>
        <span class="legend-item"><i style="background: #22c55e"></i> Take Profit</span>
      </template>
    </div>
  </div>
</template>

<style scoped>
.chart-host {
  width: 100%;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--border-subtle);
}

.chart-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin-top: 8px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.legend-item i {
  display: inline-block;
  width: 12px;
  height: 3px;
  border-radius: 2px;
}
</style>
