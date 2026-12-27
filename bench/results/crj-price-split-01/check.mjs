import {frontiers, scalarChecks} from './preference.mjs'
import {traps} from './traps.mjs'
import { relation, check, feasible, graph, inspect, sum, uses } from './model.mjs'
import { race } from './race.mjs'
import { worst } from './cut.mjs'
import { lottery } from './game.mjs'
import { terraces } from './terraces.mjs'
import { levels } from './levels.mjs'
import { lower } from './lower.mjs'

// Enumerate all physical prefixes, without clauses or a flow network.
// Decide every pair from the actual delivered bags, including cycles.
function alternatives(g, model, meeting) {
  const endpoints = new Map()
  for (const [r, {events}] of model.streams) {
    const prefixes = [new Set()]
    const seen = new Set()
    for (const [v, x] of events) {
      check(!seen.has(v), 'a cursor revisited a posting')
      seen.add(v)
      const a = new Set(prefixes.at(-1))
      if (x !== null) a.add(x)
      prefixes.push(a)
    }
    endpoints.set(r, prefixes)
  }
  const feasiblePlans = [], lengths = new Map()
  let examined = 0
  function enumerate(i) {
    if (i < g.roots.length) {
      const r = g.roots[i]
      for (let k = 0; k < endpoints.get(r).length; k++) {
        lengths.set(r, k)
        enumerate(i + 1)
      }
      return
    }
    examined++
    const ok = g.demands.every(([s, t]) => {
      const f = endpoints.get(s), r = endpoints.get(t)
      const a = lengths.get(s), b = lengths.get(t)
      if (a + 1 === f.length || b + 1 === r.length) return true
      return f[a].has(t - g.n) || r[b].has(s) ||
        (meeting && [...f[a]].some(v => r[b].has(v)))
    })
    check(feasible(model, lengths) === ok, 'clause translation')
    if (ok) feasiblePlans.push({lengths: new Map(lengths), counts: uses(model, lengths)})
  }
  enumerate(0)
  return {examined, feasiblePlans}
}

// Independently maximize over *all* truncations 1..m at each key.
// No extreme-price simplification in this verifier.
function checkRatio(model, plans, run, m) {
  const w = worst(model, run.lengths, m)
  const seen = uses(model, run.lengths)
  let maximum = -Infinity
  let bestCommon = 1
  for (const {counts} of plans) {
    let gap = 0
    const uniform = Array.from({length: m}, () => [0, 0])
    for (const v of new Set([...seen.keys(), ...counts.keys()])) {
      const k = seen.get(v) ?? 0, b = counts.get(v) ?? 0
      let best = -Infinity
      for (let j = 1; j <= m; j++) {
        const a = Math.min(k, j), c = Math.min(b, j)
        best = Math.max(best, w.b * a - w.a * c)
        uniform[j - 1][0] += a
        uniform[j - 1][1] += c
      }
      gap += best
    }
    for (const [a, c] of uniform) {
      check(c > 0 && a * w.b <= c * w.a, 'uniform tariff')
      bestCommon = Math.max(bestCommon, a / c)
    }
    maximum = Math.max(gap, maximum)
  }
  check(maximum === 0, 'price oracle disagrees with full prefix enumeration')
  return {steps: w.steps, strict: w.a / w.b > bestCommon, a: w.a, b: w.b}
}

// At a three-copy key the middle truncation is available to the verifier,
// including queries where the observed plan never touches that key.
function checkPayments(model, plans, run, shape) {
  const {accounts, lengths} = run
  const online = uses(model, lengths)
  const events = new Map()
  for (const [r, v, reply] of run.log) {
    const i = events.get(r) ?? 0
    const expected = model.streams.get(r).events[i]
    check(v === expected[0] && reply === expected[1], 'reply or key changed')
    events.set(r, i + 1)
  }
  const all = sum(accounts.payments, e => e.d)
  const limit = (v, count) => sum(shape(v), ([j, amount]) => amount * Math.min(j, count))
  const paid = new Map()
  for (const {v, r, rank, d} of accounts.payments) {
    check(model.streams.get(r).events[rank - 1][0] === v, 'stale credit')
    paid.set(v, (paid.get(v) ?? 0) + d)
  }
  for (const [v, k] of online) check(paid.get(v) >= limit(v, k), 'delivery payment')
  for (const plan of plans) {
    const inside = new Map()
    for (const {r, rank, v, d} of accounts.payments) {
      if (rank <= plan.lengths.get(r)) inside.set(v, (inside.get(v) ?? 0) + d)
    }
    check(2 * sum(inside.values()) >= all, 'compulsory choice')
    for (const [v, x] of inside) check(x <= limit(v, plan.counts.get(v)), 'inside budget')
    // For a fixed comparator the largest difference sets every marginal
    // after b to its envelope when k>b. When k<b keep only mandatory units.
    let difference = 0
    for (const v of new Set([...online.keys(), ...plan.counts.keys()])) {
      const a = online.get(v) ?? 0, b = plan.counts.get(v) ?? 0
      if (a > b) difference += limit(v, a) - limit(v, b)
      else if (a === 0 && b > 0) difference -= limit(v, 1)
    }
    const allowance = sum(plan.counts, ([v, b]) => limit(v, b))
    check(difference <= allowance, 'marginal envelope bound')
  }
  return accounts.payments.filter(({r, rank}) => rank > lengths.get(r)).length
}

function trial(stats, g, meeting, m) {
  const model = inspect(g, meeting)
  const {feasiblePlans, examined} = alternatives(g, model, meeting)
  stats.preferenceRuns += frontiers(g,model,meeting,m,feasiblePlans)
  stats.models++
  stats.vectors += examined
  stats.feasible += feasiblePlans.length
  const common = () => [[m, 1]]
  const flexible = v => v.startsWith('f/')
    ? [[1, 2], [m, 3]]
    : [[m, 2], [1, 1], [2, 1]]
  for (const shape of [common, flexible]) {
    for (const rotate of [true, false]) {
      const run = race(g, meeting, shape, rotate)
      stats.unfinished += checkPayments(model, feasiblePlans, run, shape)
      const w = checkRatio(model, feasiblePlans, run, m)
      if (shape === common) check(w.a <= (1 + m) * w.b, 'plateau factor')
      stats.runs++
      stats.steps += w.steps
      stats.longest = Math.max(stats.longest, w.steps)
      stats.separations += Number(w.strict)
      stats.ties += run.ties
      stats.free += run.free
    }
  }
}

function tests() {
  const stats = {models: 0, vectors: 0, feasible: 0, runs: 0, steps: 0,
    longest: 0, separations: 0, ties: 0, free: 0, unfinished: 0, preferenceRuns: 0}
  for (const meeting of [false, true]) {
    for (let e = 0; e < 16; e++) {
      for (let a = 1; a < 16; a++) {
        trial(stats, graph(2, relation(2, e), relation(2, a)), meeting, 2)
      }
    }
    // Three-source stars with a common target, including self reachability.
    for (const e of [0, 3, 6, 8, 12, 16, 42, 49, 72, 73, 74, 80, 84, 98, 129, 146, 273, 328]) {
      trial(stats, graph(3, relation(3, e), [[0, 2], [1, 2], [2, 2]]), meeting, 3)
    }
  }
  for (const m of [1, 2, 3]) {
    const edges = [[0, 3], [1, 3], [2, 3], [5, 4], [6, 4], [7, 4], [8, 4], [9, 4]]
    const pairs = [[0, 4], [1, 4], [2, 4]]
    trial(stats, graph(10, edges, pairs), true, m)
    trial(stats, graph(10, edges.map(([x,y]) => [y,x]), pairs.map(([x,y]) => [y,x])), false, m)
  }
  check(stats.free > 0 && stats.unfinished > 0 && stats.separations > 0, 'inactive control')
  return stats
}

// Endpoint ratios have integer bills. Arbitrary concave prices need not.
function denominatorCheck() {
  const g = graph(6, [[0, 2], [1, 2], [3, 4], [4, 5]], [[0, 5], [1, 5]])
  const model = inspect(g, true)
  const {feasiblePlans} = alternatives(g, model, true)
  const online = new Map(model.roots.map(r => [r, r < g.n ? 3 : 0]))
  const scaled = counts => sum(counts, ([, k]) => 101 + Math.min(1, k - 1))
  const bill = scaled(uses(model, online))
  const best = Math.min(...feasiblePlans.map(plan => scaled(plan.counts)))
  const endpoint = worst(model, online, 2)
  check(bill === 506 && best === 505, 'interior tariff denominator')
  check(endpoint.a === 6 && endpoint.b === 5, 'endpoint tariff witness')
}

denominatorCheck()

console.log(JSON.stringify({checks: tests(), families: lower(), game: lottery(),
  support: terraces(), levels: levels(), scalars: scalarChecks(), traps: traps()}, null, 2))
