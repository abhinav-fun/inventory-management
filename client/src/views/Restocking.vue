<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <!-- Success banner after an order is submitted -->
      <div v-if="placedOrder" class="success-banner">
        {{ t('restocking.orderPlaced', { orderNumber: placedOrder.order_number }) }}
      </div>

      <!-- Budget slider -->
      <div class="card budget-card">
        <div class="budget-header">
          <span class="budget-label">{{ t('restocking.budget') }}</span>
          <span class="budget-amount">
            {{ currencySymbol }}{{ Math.round(budget).toLocaleString() }}
            <span class="budget-max">{{ t('restocking.of') }} {{ currencySymbol }}{{ sliderMax.toLocaleString() }}</span>
          </span>
        </div>
        <input
          type="range"
          class="budget-slider"
          min="0"
          :max="sliderMax"
          :step="step"
          v-model.number="budget"
          :disabled="sliderMax === 0"
        />
      </div>

      <!-- Summary stats -->
      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.selectedTotal') }}</div>
          <div class="stat-value">{{ currencySymbol }}{{ Math.round(selectedTotal).toLocaleString() }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.recommendedCount') }}</div>
          <div class="stat-value">{{ inBudgetItems.length }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.overBudgetCount') }}</div>
          <div class="stat-value">{{ recommendations.length - inBudgetItems.length }}</div>
        </div>
      </div>

      <!-- Note about forecast items skipped for lacking an inventory match -->
      <div v-if="unmatchedSkus.length" class="skipped-note">
        {{ unmatchedSkus.length }} {{ t('restocking.skipped') }}: {{ unmatchedSkus.join(', ') }}
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }}</h3>
          <button
            class="place-order-btn"
            :disabled="!canPlaceOrder"
            @click="placeOrder"
          >
            {{ placing ? t('restocking.placingOrder') : t('restocking.placeOrder') }}
          </button>
        </div>

        <div v-if="recommendations.length === 0" class="loading">{{ t('restocking.empty') }}</div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('restocking.table.urgency') }}</th>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.name') }}</th>
                <th>{{ t('restocking.table.category') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th>{{ t('restocking.table.gap') }}</th>
                <th>{{ t('restocking.table.qty') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.cost') }}</th>
                <th>{{ t('restocking.table.status') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in selection"
                :key="item.sku"
                :class="{ 'in-budget': item.inBudget, 'over-budget': !item.inBudget }"
              >
                <td>{{ item.urgency_rank }}</td>
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ translateProductName(item.name) }}</td>
                <td>{{ item.category }}</td>
                <td>
                  <span :class="['badge', trendClass(item.trend)]">
                    {{ t(`restocking.trend.${item.trend}`) }}
                  </span>
                </td>
                <td>{{ item.gap }}</td>
                <td>{{ item.restock_qty.toLocaleString() }}</td>
                <td>{{ currencySymbol }}{{ item.unit_cost.toLocaleString() }}</td>
                <td><strong>{{ currencySymbol }}{{ item.restock_cost.toLocaleString() }}</strong></td>
                <td>
                  <span :class="['badge', item.inBudget ? 'success' : 'neutral']">
                    {{ item.inBudget ? t('restocking.recommended') : t('restocking.overBudget') }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, onMounted, computed } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, translateProductName } = useI18n()

    const currencySymbol = computed(() => {
      return currentCurrency.value === 'JPY' ? '¥' : '$'
    })

    const loading = ref(true)
    const error = ref(null)
    const recommendations = ref([])   // urgency-ranked list from the backend
    const totalRestockCost = ref(0)    // cost to restock everything -> slider max
    const unmatchedSkus = ref([])
    const budget = ref(0)
    const placing = ref(false)
    const placedOrder = ref(null)

    const loadRecommendations = async () => {
      try {
        loading.value = true
        error.value = null
        const data = await api.getRestockRecommendations()
        recommendations.value = data.recommendations
        totalRestockCost.value = data.total_restock_cost
        unmatchedSkus.value = data.unmatched_skus
        // Default the budget to the full amount; the user drags it down to constrain.
        budget.value = Math.ceil(data.total_restock_cost)
      } catch (err) {
        error.value = 'Failed to load restock recommendations: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Greedy budget fill: walk the urgency-ranked list and include each item while the
    // running spend still fits within the budget. Because the list is pre-sorted by
    // urgency, an item is only ever included if everything more urgent that fit is already
    // accounted for — this matches "rank by urgency, then add until budget is exhausted".
    const selection = computed(() => {
      let spent = 0
      return recommendations.value.map(item => {
        const fits = spent + item.restock_cost <= budget.value
        if (fits) spent += item.restock_cost
        return { ...item, inBudget: fits }
      })
    })

    const inBudgetItems = computed(() => selection.value.filter(i => i.inBudget))
    const selectedTotal = computed(() =>
      inBudgetItems.value.reduce((sum, i) => sum + i.restock_cost, 0)
    )
    const sliderMax = computed(() => Math.ceil(totalRestockCost.value))
    // ~100 stops on the slider; guard against a 0 max (no recommendations).
    const step = computed(() => Math.max(1, Math.round(sliderMax.value / 100)))
    const canPlaceOrder = computed(() => inBudgetItems.value.length > 0 && !placing.value)

    const trendClass = (trend) => {
      const map = { increasing: 'warning', stable: 'info', decreasing: 'success' }
      return map[trend] || 'info'
    }

    const placeOrder = async () => {
      if (!canPlaceOrder.value) return
      try {
        placing.value = true
        error.value = null
        const payload = {
          items: inBudgetItems.value.map(i => ({
            sku: i.sku,
            name: i.name,
            quantity: i.restock_qty,
            unit_price: i.unit_cost
          })),
          budget: budget.value
        }
        placedOrder.value = await api.placeRestockOrder(payload)
      } catch (err) {
        error.value = 'Failed to submit restock order: ' + err.message
      } finally {
        placing.value = false
      }
    }

    onMounted(loadRecommendations)

    return {
      t,
      Math,
      loading,
      error,
      recommendations,
      unmatchedSkus,
      budget,
      placing,
      placedOrder,
      selection,
      inBudgetItems,
      selectedTotal,
      sliderMax,
      step,
      canPlaceOrder,
      trendClass,
      placeOrder,
      currencySymbol,
      translateProductName
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.25rem;
}

.budget-header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 0.75rem;
}

.budget-label {
  font-size: 0.875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748b;
}

.budget-amount {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-max {
  font-size: 0.875rem;
  font-weight: 500;
  color: #94a3b8;
  margin-left: 0.5rem;
}

.budget-slider {
  width: 100%;
  accent-color: #2563eb;
  cursor: pointer;
}

.budget-slider:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.skipped-note {
  font-size: 0.813rem;
  color: #92400e;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 6px;
  padding: 0.625rem 0.875rem;
  margin-bottom: 1.25rem;
}

.success-banner {
  font-size: 0.938rem;
  font-weight: 600;
  color: #065f46;
  background: #d1fae5;
  border: 1px solid #6ee7b7;
  border-radius: 8px;
  padding: 0.875rem 1rem;
  margin-bottom: 1.25rem;
}

.place-order-btn {
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 6px;
  padding: 0.5rem 1.25rem;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
  transform: translateY(-1px);
  box-shadow: 0 2px 4px rgba(37, 99, 235, 0.3);
}

.place-order-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* In-budget rows are emphasised; over-budget rows are dimmed. */
tr.in-budget {
  background: #f0fdf4;
}

tr.over-budget {
  opacity: 0.55;
}

.badge.neutral {
  background: #f1f5f9;
  color: #64748b;
}
</style>
