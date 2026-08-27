<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>

      <!-- Budget control -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budgetTitle') }}</h3>
          <span class="budget-readout">{{ formatMoney(budget) }}</span>
        </div>

        <div class="budget-body">
          <input
            type="range"
            class="budget-slider"
            :min="0"
            :max="maxBudget"
            :step="sliderStep"
            v-model.number="budget"
            :aria-label="t('restocking.budgetTitle')"
          />
          <div class="slider-scale">
            <span>{{ formatMoney(0) }}</span>
            <span class="scale-hint">{{ t('restocking.fullCoverage') }}: {{ formatMoney(fullCoverageCost) }}</span>
            <span>{{ formatMoney(maxBudget) }}</span>
          </div>
        </div>

        <div class="stats-grid budget-stats">
          <div class="stat-card info">
            <div class="stat-label">{{ t('restocking.allocated') }}</div>
            <div class="stat-value">{{ formatMoney(recommendation.totalCost) }}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">{{ t('restocking.unspent') }}</div>
            <div class="stat-value">{{ formatMoney(recommendation.unspent) }}</div>
          </div>
          <div class="stat-card success">
            <div class="stat-label">{{ t('restocking.demandCoverage') }}</div>
            <div class="stat-value">{{ recommendation.coveragePct }}%</div>
          </div>
          <div class="stat-card warning">
            <div class="stat-label">{{ t('restocking.longestLeadTime') }}</div>
            <div class="stat-value">
              {{ recommendation.maxLeadTimeDays }}<span class="unit">{{ t('restocking.daysShort') }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Recommendations -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">
            {{ t('restocking.recommended') }} ({{ recommendation.lines.length }})
          </h3>
          <button
            class="btn-primary"
            :disabled="!canSubmit"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="submitMessage" :class="['submit-banner', submitFailed ? 'is-error' : 'is-success']">
          {{ submitMessage }}
        </div>

        <div v-if="!recommendation.lines.length" class="empty-state">
          {{ t('restocking.noneAffordable') }}
        </div>

        <div v-else class="table-container">
          <table class="restock-table">
            <thead>
              <tr>
                <th class="col-sku">{{ t('restocking.table.sku') }}</th>
                <th class="col-name">{{ t('restocking.table.itemName') }}</th>
                <th class="col-trend">{{ t('restocking.table.trend') }}</th>
                <th class="col-num">{{ t('restocking.table.shortfall') }}</th>
                <th class="col-num">{{ t('restocking.table.orderQty') }}</th>
                <th class="col-num">{{ t('restocking.table.unitCost') }}</th>
                <th class="col-num">{{ t('restocking.table.lineTotal') }}</th>
                <th class="col-num">{{ t('restocking.table.leadTime') }}</th>
                <th class="col-supplier">{{ t('restocking.table.supplier') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in recommendation.lines" :key="line.item_sku">
                <td class="col-sku"><strong>{{ line.item_sku }}</strong></td>
                <td class="col-name">
                  {{ translateProductName(line.item_name) }}
                  <span v-if="line.fulfillment === 'partial'" class="badge warning partial-tag">
                    {{ t('restocking.partial') }}
                  </span>
                </td>
                <td class="col-trend">
                  <span :class="['badge', line.trend]">{{ t(`trends.${line.trend}`) }}</span>
                </td>
                <td class="col-num">{{ line.shortfall.toLocaleString() }}</td>
                <td class="col-num"><strong>{{ line.quantity.toLocaleString() }}</strong></td>
                <td class="col-num">{{ formatMoney(line.unit_cost, 2) }}</td>
                <td class="col-num"><strong>{{ formatMoney(line.line_total) }}</strong></td>
                <td class="col-num">{{ line.lead_time_days }}{{ t('restocking.daysShort') }}</td>
                <td class="col-supplier">{{ line.supplier }}</td>
              </tr>
            </tbody>
            <tfoot>
              <tr>
                <td colspan="6" class="foot-label">{{ t('restocking.orderTotal') }}</td>
                <td class="col-num"><strong>{{ formatMoney(recommendation.totalCost) }}</strong></td>
                <td class="col-num">{{ recommendation.maxLeadTimeDays }}{{ t('restocking.daysShort') }}</td>
                <td></td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>

      <!-- Items the budget could not reach -->
      <div v-if="recommendation.skipped.length" class="card">
        <div class="card-header">
          <h3 class="card-title">
            {{ t('restocking.notCovered') }} ({{ recommendation.skipped.length }})
          </h3>
        </div>
        <div class="skipped-list">
          <div v-for="item in recommendation.skipped" :key="item.item_sku" class="skipped-item">
            <span class="skipped-sku">{{ item.item_sku }}</span>
            <span class="skipped-name">{{ translateProductName(item.item_name) }}</span>
            <span class="skipped-cost">
              {{ t('restocking.needs') }}
              {{ formatMoney((item.forecasted_demand - item.current_demand) * item.unit_cost) }}
            </span>
          </div>
        </div>
      </div>

    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { recommendRestock, getFullCoverageCost } from '../composables/useRestocking'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, translateProductName } = useI18n()

    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(0)
    const submitting = ref(false)
    const submitMessage = ref('')
    const submitFailed = ref(false)

    // Budget is held in USD because the API is USD-only; conversion to JPY is
    // presentational and happens at format time.
    const fullCoverageCost = computed(() => getFullCoverageCost(forecasts.value))

    // Size the slider to the actual decision space: its top end is the cost of
    // closing every shortfall, so the full range is always meaningful.
    const maxBudget = computed(() => {
      const cost = fullCoverageCost.value
      if (cost <= 0) return 1000
      return Math.ceil((cost * 1.1) / 500) * 500
    })

    const sliderStep = computed(() => Math.max(25, Math.round(maxBudget.value / 200 / 25) * 25))

    const recommendation = computed(() => recommendRestock(forecasts.value, budget.value))

    const canSubmit = computed(() =>
      !submitting.value && recommendation.value.lines.length > 0
    )

    const formatMoney = (amount, decimals = 0) => {
      return decimals > 0
        ? formatCurrencyWithDecimals(amount, currentCurrency.value, decimals)
        : formatCurrency(amount, currentCurrency.value)
    }

    const loadForecasts = async () => {
      try {
        loading.value = true
        error.value = null
        forecasts.value = await api.getDemandForecasts()
        // Open at 75% of full coverage. Cost is heavily concentrated in three
        // items (~90% of the total), so lower fractions fund only one line;
        // 75% lands on a mix of full and partial lines with items still
        // uncovered, which shows what the slider actually does.
        budget.value = Math.round(getFullCoverageCost(forecasts.value) * 0.75 / 25) * 25
      } catch (err) {
        error.value = 'Failed to load demand forecasts: ' + err.message
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      submitting.value = true
      submitMessage.value = ''
      submitFailed.value = false

      try {
        const payload = {
          budget: budget.value,
          items: recommendation.value.lines.map(line => ({
            item_sku: line.item_sku,
            item_name: line.item_name,
            quantity: line.quantity,
            unit_cost: line.unit_cost,
            lead_time_days: line.lead_time_days,
            supplier: line.supplier
          }))
        }

        const created = await api.createRestockOrder(payload)
        submitFailed.value = false
        submitMessage.value = t('restocking.submitted', {
          orderNumber: created.order_number,
          date: created.expected_delivery
        })
      } catch (err) {
        submitFailed.value = true
        submitMessage.value = (err.response?.data?.detail)
          || ('Failed to place order: ' + err.message)
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadForecasts)

    return {
      t,
      loading,
      error,
      budget,
      maxBudget,
      sliderStep,
      fullCoverageCost,
      recommendation,
      canSubmit,
      submitting,
      submitMessage,
      submitFailed,
      placeOrder,
      formatMoney,
      translateProductName
    }
  }
}
</script>

<style scoped>
.budget-body {
  padding: 0.5rem 0 0.25rem;
}

.budget-readout {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}

.budget-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 6px;
  border-radius: 3px;
  background: #e2e8f0;
  outline: none;
  margin: 0.5rem 0 0.75rem;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #3b82f6;
  border: 3px solid #ffffff;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

.budget-slider::-moz-range-thumb {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #3b82f6;
  border: 3px solid #ffffff;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

.budget-slider:focus-visible {
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.35);
}

.slider-scale {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
}

.scale-hint {
  font-weight: 500;
}

.budget-stats {
  margin-top: 1.25rem;
  margin-bottom: 0;
}

.unit {
  font-size: 0.875rem;
  font-weight: 500;
  color: #64748b;
  margin-left: 0.25rem;
}

.btn-primary {
  background: #3b82f6;
  color: #ffffff;
  border: none;
  border-radius: 6px;
  padding: 0.625rem 1.25rem;
  font-size: 0.938rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s;
}

.btn-primary:hover:not(:disabled) {
  background: #2563eb;
}

.btn-primary:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.submit-banner {
  margin: 0 0 1rem;
  padding: 0.75rem 1rem;
  border-radius: 6px;
  font-size: 0.938rem;
  font-weight: 500;
}

.submit-banner.is-success {
  background: #dcfce7;
  color: #15803d;
  border: 1px solid #86efac;
}

.submit-banner.is-error {
  background: #fee2e2;
  color: #b91c1c;
  border: 1px solid #fca5a5;
}

.empty-state {
  padding: 2rem;
  text-align: center;
  color: #64748b;
}

.restock-table {
  table-layout: fixed;
  width: 100%;
}

.col-sku { width: 100px; }
.col-name { width: 230px; }
.col-trend { width: 110px; }
.col-num { width: 105px; text-align: right; font-variant-numeric: tabular-nums; }
.col-supplier { width: 190px; color: #64748b; }

.partial-tag {
  margin-left: 0.5rem;
  font-size: 0.688rem;
}

.restock-table tfoot td {
  border-top: 2px solid #e2e8f0;
  background: #f8fafc;
  font-weight: 600;
}

.foot-label {
  text-align: right;
  color: #64748b;
}

.skipped-list {
  display: flex;
  flex-direction: column;
}

.skipped-item {
  display: grid;
  grid-template-columns: 100px 1fr auto;
  gap: 1rem;
  align-items: center;
  padding: 0.75rem 0;
  border-bottom: 1px solid #f1f5f9;
  font-size: 0.938rem;
}

.skipped-item:last-child {
  border-bottom: none;
}

.skipped-sku {
  font-weight: 600;
  color: #0f172a;
}

.skipped-name {
  color: #334155;
}

.skipped-cost {
  color: #64748b;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
}
</style>
