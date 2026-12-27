import { check, feasible, uses, inspect, graph, sum, relation } from './model.mjs'
import { twin } from './lower.mjs'
import { Linear } from './simplex.mjs'

// Scale all variables and flows by lambda = 1/R. Then every constraint
// has nonnegative right hand side and lambda is the sole objective.
function compact(model, m) {
  const lp = new Linear(), scale = lp.variable(1)
  lp.le([[scale, 1]], 1)
  const balance = [[], []]
  const node = () => balance.push([]) - 1
  function arc(i, j, capacity = null) {
    const amount = lp.variable()
    balance[i].push([amount, -1])
    balance[j].push([amount, 1])
    if (capacity) lp.le([[amount, 1], ...capacity], 1)
  }

  const chains = new Map(), occurrences = new Map()
  for (const [r, {events}] of model.streams) {
    const forward = r < model.n, chain = [null]
    for (const [v] of events) {
      const x = lp.variable(), point = node()
      lp.le([[x, 1], [scale, -1]])
      if (chain.length > 1) {
        const prev = chain.at(-1)
        lp.le([[x, 1], [prev.x, -1]])
        if (forward) arc(prev.point, point)
        else arc(point, prev.point)
      }
      chain.push({x, point})
      if (!occurrences.has(v)) occurrences.set(v, [])
      occurrences.get(v).push({x, point, forward})
    }
    chains.set(r, chain)
  }
  check(model.clauses.length > 0, 'free case')
  for (const {s, t, x, y} of model.clauses) {
    const a = chains.get(s)[x], b = chains.get(t)[y]
    lp.le([[scale, 1], [a.x, -1], [b.x, -1]])
    arc(a.point, b.point)
  }

  for (const items of occurrences.values()) {
    const u = lp.variable(), h = lp.variable(), t = lp.variable()
    lp.le([[u, 1], [scale, -1]])
    lp.le([[t, 1], [scale, -1]])
    lp.le([[u, 1], [h, -1]])
    lp.le([[h, 1], [u, -m]])
    const top = [[t, m], [h, -1]]
    const hub = node(), forward = items[0].forward
    for (const item of items) {
      check(forward === item.forward, 'cross-role charge')
      const z = lp.variable()
      lp.le([[item.x, 1], [u, -1]])
      lp.le([[item.x, 1], [t, -1], [z, -1]])
      top.push([z, 1])
      if (forward) arc(hub, item.point, [])
      else arc(item.point, hub, [])
    }
    lp.le(top)
    const rate = [[h, -1], [u, 1]]
    if (forward) arc(0, hub, rate)
    else arc(hub, 1, rate)
    balance[0].push([h, 1])
    balance[1].push([h, -1])
  }
  balance.forEach(row => lp.eq(row))
  const {x, d, value, pivots} = lp.solve()
  check(value === x[scale] && value > 0n, 'zero reciprocal')
  return {x, d, value, chains, pivots}
}

// Sample all positive-probability threshold intervals, with exact weights.
function decode(model, solution) {
  const {x, value, chains} = solution
  const endpoints = new Set([0n, value])
  for (const [r, chain] of chains) {
    for (const {x: i} of chain.slice(1)) {
      endpoints.add(r < model.n ? x[i] : value - x[i])
    }
  }
  const order = [...endpoints].sort((a,b) => a === b ? 0 : a < b ? -1 : 1)
  const draws = []
  for (let j = 1; j < order.length; j++) {
    const t = order[j] + order[j - 1]
    const lengths = new Map()
    for (const [r, chain] of chains) {
      const accepts = i => r < model.n ? 2n * x[i] >= t : 2n * (value - x[i]) < t
      lengths.set(r, chain.slice(1).filter(({x: i}) => accepts(i)).length)
    }
    check(feasible(model, lengths), 'draw violates a demand')
    draws.push({mass: order[j] - order[j - 1], counts: uses(model, lengths), lengths})
  }
  return draws
}

// A second LP builds the complete finite payoff matrix. For each forward
// vector take the least sufficient reverse vector. Larger prefixes can only
// increase every cost, also under mixtures and intermediate truncations.
function purePlans(model) {
  const options = new Map(), lengths = new Map()
  for (const r of model.roots) {
    lengths.set(r, 0)
    if (r < model.n) options.set(r, new Set([0]))
  }
  for (const {s, x} of model.clauses) options.get(s).add(x)
  const sources = [...options.keys()]
  const plans = []
  function visit(i) {
    if (i === sources.length) {
      for (const r of model.roots) if (r >= model.n) lengths.set(r, 0)
      for (const {s, t, x, y} of model.clauses) {
        if (lengths.get(s) < x) lengths.set(t, Math.max(y, lengths.get(t)))
      }
      check(feasible(model, lengths), 'failed pure plan')
      plans.push(uses(model, lengths))
      return
    }
    const r = sources[i]
    for (const value of options.get(r)) {
      lengths.set(r, value)
      visit(i + 1)
    }
  }
  visit(0)
  return plans
}

function full(model, m, sol, report) {
  const draws = decode(model, sol)
  const pure = purePlans(model)
  const maxCopies = new Map()
  for (const counts of [...pure, ...draws.map(w => w.counts)]) {
    for (const [v, k] of counts) maxCopies.set(v, Math.max(k, maxCopies.get(v) ?? 0))
  }
  const repeated = [...maxCopies].filter(([, n]) => n > 1)
  const price = new Map()
  const lp = new Linear()
  const weight = pure.map(() => lp.variable(1))
  const bill = counts => sum(counts, ([v,k]) => Math.min(price.get(v) ?? 1, k))
  let tight = 0
  function scenario(i) {
    if (i < repeated.length) {
      const [key, size] = repeated[i]
      for (let j = 1; j <= Math.min(size, m); j++) {
        price.set(key, j)
        scenario(i + 1)
      }
      return
    }
    const costs = pure.map(bill)
    const best = Math.min(...costs)
    check(best > 0, 'free optimum in payoff matrix')
    lp.le(costs.map((c, i) => [weight[i], c]), best)
    const expected = draws.reduce((a, w) => a + w.mass * BigInt(bill(w.counts)), 0n)
    const bound = sol.d * BigInt(best)
    check(expected <= bound, 'decoded mixture failed')
    if (expected === bound) tight++
  }
  scenario(0)
  check(tight > 0, 'optimum not attained')
  const result = lp.solve()
  check(result.value * sol.d === sol.value * result.d, 'game and flow disagree')
  check(2n * sol.d <= BigInt(m + 1) * sol.value, 'randomized bound')
  if (report) {
    // Export a sparse saddle witness. The second verifier gets no payoff matrix.
    const sparse = []
    result.dual.forEach((weight, pos) => {
      if (!weight) return
      const price = {}
      for (const [key, size] of repeated.slice().reverse()) {
        const base = Math.min(m, size)
        price[key] = 1 + (pos % base)
        pos = Math.floor(pos / base)
      }
      check(pos === 0, 'scenario number')
      sparse.push({price, weight})
    })
    const {n, clauses} = model
    const keys = [...model.streams].map(([r, cursor]) => [r, cursor.events.map(v => v[0])])
    const policy = draws.map(({mass, lengths}) => ({mass, plan: [...lengths]}))
    report({m, n, clauses, keys, policy, sparse, units: result.d, value: result.value})
  }
  return {plans: pure.length, scenarios: lp.rows.length, support: draws.length, tight}
}

function lottery(report) {
  const stats = {comparisons: 0, schedules: 0, tariffs: 0, maxSupport: 0,
    fractional: 0, nontrivial: 0, twins: []}
  function exercise(model, m) {
    const sol = compact(model, m)
    const matrix = full(model, m, sol, report)
    stats.comparisons++
    stats.schedules += matrix.plans
    stats.tariffs += matrix.scenarios
    stats.maxSupport = Math.max(stats.maxSupport, matrix.support)
    stats.fractional += Number(matrix.support > 1)
    stats.nontrivial += Number(sol.value < sol.d)
    return sol
  }

  for (const meeting of [false, true]) {
    for (let mask = 0; mask < 16; mask++) {
      for (let a = 1; a < 16; a++) {
        exercise(inspect(graph(2, relation(2, mask), relation(2, a)), meeting), 2)
      }
    }
  }
  for (const m of [1, 2, 3, 4, 5]) {
    // For m > 1 multiple roots share each chain. All assigned scenarios, including
    // every interior cap, go into the full matrix.
    for (const x of [1, 3]) {
      const sol = exercise(inspect(twin(m, x), true), m)
      const high = m * x + 2 * m, low = x + 2 * m
      check(BigInt(high + low) * sol.value === BigInt(2 * low) * sol.d,
        'lottery lower bound on equal chains')
      stats.twins.push({m, x, numerator: high + low, denominator: 2 * low})
    }
  }
  return stats
}

export { lottery }
