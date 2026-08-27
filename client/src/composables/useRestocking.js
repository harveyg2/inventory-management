// Restocking recommendation logic.
//
// Kept as pure functions (no reactive state) so a view can call them from a
// computed property and get instant, synchronous results as the budget slider
// moves. Running this server-side would mean an HTTP round trip per slider tick.

// Relative weighting applied to an item's demand gap. Items already trending
// down don't get restocked at all, so their weight is zero.
const TREND_WEIGHT = {
  increasing: 1.5,
  stable: 1.0,
  decreasing: 0
}

/**
 * Shortfall is the demand the current stock position does not cover.
 * Zero or negative means demand is flat or falling — nothing to restock.
 */
export function getShortfall(forecast) {
  return forecast.forecasted_demand - forecast.current_demand
}

/**
 * Urgency ranks items by *relative* gap rather than absolute unit count.
 * Without normalising by current demand, a high-volume item with a small
 * proportional gap (filters: 150 of 800) would always outrank a low-volume item
 * in genuine trouble (widgets: 150 of 300).
 */
export function getUrgency(forecast) {
  const shortfall = getShortfall(forecast)
  if (shortfall <= 0) return 0

  const weight = TREND_WEIGHT[forecast.trend] ?? 1.0
  const base = forecast.current_demand > 0
    ? shortfall / forecast.current_demand
    : 1
  return base * weight
}

/**
 * Total cost of closing every restockable item's shortfall in full.
 * Used to size the budget slider so its range always spans the real decision.
 */
export function getFullCoverageCost(forecasts = []) {
  return forecasts.reduce((sum, f) => {
    const shortfall = getShortfall(f)
    if (shortfall <= 0 || !f.unit_cost) return sum
    if (TREND_WEIGHT[f.trend] === 0) return sum
    return sum + shortfall * f.unit_cost
  }, 0)
}

/**
 * Greedily fill `budget` with the most urgent shortfalls first.
 *
 * Where an item's full shortfall doesn't fit, a partial quantity is taken and
 * the walk *continues* — a cheaper item further down the ranking may still fit
 * in what's left, so stopping at the first miss would strand budget.
 */
export function recommendRestock(forecasts = [], budget = 0) {
  const candidates = forecasts
    .filter(f => getShortfall(f) > 0 && f.unit_cost > 0 && TREND_WEIGHT[f.trend] !== 0)
    .map(f => ({ forecast: f, shortfall: getShortfall(f), urgency: getUrgency(f) }))
    .sort((a, b) => b.urgency - a.urgency)

  const lines = []
  let remaining = budget

  for (const { forecast, shortfall } of candidates) {
    const cost = forecast.unit_cost
    if (remaining < cost) continue

    const affordableQty = Math.floor(remaining / cost)
    const quantity = Math.min(shortfall, affordableQty)
    if (quantity < 1) continue

    const lineTotal = round2(quantity * cost)
    lines.push({
      item_sku: forecast.item_sku,
      item_name: forecast.item_name,
      quantity,
      unit_cost: cost,
      lead_time_days: forecast.lead_time_days ?? 0,
      supplier: forecast.supplier ?? null,
      line_total: lineTotal,
      shortfall,
      trend: forecast.trend,
      // Surfaced in the UI so a partial line reads as a deliberate
      // budget-constrained choice rather than a miscalculation.
      fulfillment: quantity >= shortfall ? 'full' : 'partial'
    })
    remaining = round2(remaining - lineTotal)
  }

  const totalCost = round2(lines.reduce((s, l) => s + l.line_total, 0))
  const totalShortfallUnits = candidates.reduce((s, c) => s + c.shortfall, 0)
  const coveredUnits = lines.reduce((s, l) => s + l.quantity, 0)

  return {
    lines,
    totalCost,
    unspent: round2(budget - totalCost),
    // Longest lead time drives the order's delivery date: the order isn't
    // complete until its slowest line lands.
    maxLeadTimeDays: lines.length ? Math.max(...lines.map(l => l.lead_time_days)) : 0,
    coveredUnits,
    totalShortfallUnits,
    coveragePct: totalShortfallUnits > 0
      ? Math.round((coveredUnits / totalShortfallUnits) * 100)
      : 0,
    skipped: candidates
      .filter(c => !lines.some(l => l.item_sku === c.forecast.item_sku))
      .map(c => c.forecast)
  }
}

function round2(n) {
  return Math.round(n * 100) / 100
}
