import { check, inspect, graph, sum, Search, feasible, uses } from './model.mjs'
import { Linear } from './simplex.mjs'

// A prefix instance on which every exact lottery needs n+1 plans.
// Group i starts four forward and four reverse searches. All pairs
// (source in i, target in j<=i) are requested. No target is reachable.
function build(n) {
  let serial = 0
  const edges = [], demands = [], targets = [], groups = new Map()
  const width = 6 * n + 3
  function chain(group, tail, entrance, reverse) {
    const link = (a, b) => edges.push(reverse ? [b, a] : [a, b])
    const base = serial++
    let end = base
    for (let k = 1; k < tail; k += 2) {
      link(end, serial)
      end = serial++
    }
    const roots = []
    for (let k = 0; k < 4; k++) {
      let head = base
      for (let h = 0; h < entrance; h++) {
        link(serial, head)
        head = serial++
      }
      roots.push(head)
      groups.set(head, group)
    }
    return roots
  }
  for (let i = 1; i <= n; i++) {
    const left = chain(i, width + 2 * i, 1, false)
    targets.push(...chain(i, width - 2 * i, 1 + i, true))
    for (const s of left) for (const t of targets) demands.push([s, t])
  }
  return {g: graph(serial, edges, demands), groups, width}
}

function expectedCost(n, width, j, k) {
  const bill = n * (width + 8) + n * (n + 1) + 2 * j * (j + 1)
  return bill + 3 * width * Math.abs(j - k) + j * (j + 1) - k * (k + 1)
}

function physical(n, meeting) {
  const {g, groups, width} = build(n)
  const truth = inspect(g, meeting)
  // Check the exhaustion clauses, including the costly END deliveries.
  check(truth.clauses.length === 8 * n * (n + 1), 'clause inventory')
  for (const {s, t, x, y} of truth.clauses) {
    check(x === truth.streams.get(s).events.length, 'short left proof')
    check(y === truth.streams.get(t).events.length, 'short right proof')
    check(groups.get(s) >= groups.get(t - g.n), 'extra pair')
  }
  const owner = new Map()
  for (const [r, {events}] of truth.streams) {
    const i = groups.get(r % g.n)
    check(events.length === width + 2 + (r < g.n ? 2 * i : 0), 'chain length')
    const search = new Search(r, g)
    for (const [id, x] of events) {
      check(search.head === id, 'physical head')
      search.deliver()
      check(search.events.at(-1)[1] === x, 'physical drift')
      if (owner.has(id)) check(owner.get(id) === i, 'aliased groups')
      owner.set(id, i)
    }
    check(search.finished, 'unfinished chain')
  }
  // Each comparator picks the high tariff on the exact keys it skips.
  const costs = Array.from({length: n + 1}, () => [])
  for (let k = 0; k <= n; k++) {
    const lengths = new Map()
    for (const [r, {events}] of truth.streams) {
      const selected = (groups.get(r % g.n) <= k) === (r >= g.n)
      lengths.set(r, selected ? events.length : 0)
    }
    check(feasible(truth, lengths), 'bad plan')
    const counts = uses(truth, lengths)
    for (let j = 0; j <= n; j++) {
      const v = sum(counts, ([key, hits]) => {
        check(hits === 1 || hits === 4, 'copy count')
        return (owner.get(key) <= j) === key.startsWith('r/') ? 1 : hits
      })
      check(v === expectedCost(n, width, j, k), 'cost mismatch')
      costs[j].push(v)
    }
  }
  return costs
}

// Check the saddle against the complete reduced game. Use the same
// units on every column so the minimax argument is a signed difference.
function saddle(costs) {
  const n = costs.length - 1, width = 6 * n + 3
  const adversary = costs.map((_, j) => j === 0 ? 3 * width + 2 :
    j === n ? 3 * width - 2 * n : 2)
  check(sum(adversary) === 6 * width && Math.min(...adversary) > 0, 'adversary')
  const den = sum(costs.entries(), ([j, row]) => adversary[j] * row[j])
  const num = sum(costs.entries(), ([j, row]) => adversary[j] * row[0])
  check((num - den) * (428 * n + 698) === den * (484 * n + 241), 'closed form')
  const step = 4 * num - 6 * den
  const mix = costs.map((_, k) => k === 0 ? 3 * width * den + step :
    k === n ? 3 * width * den - n * step : step)
  check(sum(mix) === 6 * width * den && Math.min(...mix) > 0, 'support')
  for (const [j, row] of costs.entries()) {
    check(sum(row.entries(), ([k, v]) => v * mix[k]) === 6 * width * num * row[j], 'upper certificate')
    check(sum(costs.entries(), ([i, r]) => adversary[i] * r[j]) === num,
      'lower certificate')
  }
  const lp = new Linear()
  const weights = mix.map(() => lp.variable(1))
  for (const [j, row] of costs.entries()) lp.le(row.map((v, i) => [weights[i], v]), row[j])
  const {x, value, d} = lp.solve()
  check(value * BigInt(num) === d * BigInt(den), 'game value')
  x.forEach((v, i) => check(v * BigInt(sum(mix)) === value * BigInt(mix[i]), 'game mass'))
  return {n, num, den, mix, adversary}
}

// Retain all plans in the comparator. Allow the lottery to choose
// from an arbitrary nonempty subset and solve every restricted game.
function limits(costs, sol) {
  const {n, num, den} = sol
  const best = Array(n + 2).fill(null)
  const a = 4n * BigInt(num) - 6n * BigInt(den)
  for (let mask = 1; mask < (1 << (n + 1)); mask++) {
    const lp = new Linear()
    const chosen = []
    for (let k = 0; k <= n; k++) if (mask & (1 << k)) chosen.push(k)
    const t = chosen.length
    const weights = chosen.map(() => lp.variable(1))
    for (const [j, row] of costs.entries()) {
      lp.le(chosen.map((k, i) => [weights[i], row[k]]), row[j])
    }
    const {d, value} = lp.solve()
    const delta = d * BigInt(den) - value * BigInt(num)
    check(t === n + 1 ? delta === 0n : delta > 0n, 'nonunique support')
    const b = BigInt((t + 1) ** 2)
    // G = den/(6Z), D = 3Z, a in the test has units of 2*den.
    const rhs = a * BigInt(n) * (BigInt(n * n) - b) * value
    const lhs = 12n * b * BigInt(den) * delta
    check(lhs >= rhs, 'curvature')
    const last = best[t]
    if (!last || last.d * value > last.value * d) best[t] = {d, value}
  }
  return best.slice(1).map(({d, value}) => [String(d), String(value)])
}

function coarsen(costs, {n, num, den, mix}) {
  const total = BigInt(sum(mix))
  for (let b = 1; b <= n; b++) {
    const h = Math.ceil(n / b)
    const mult = BigInt(h * (n % h || h))
    const sparse = mix.map(() => 0n)
    for (let k = 0; k <= n; k++) {
      const x = BigInt(mix[k]) * mult
      const l = k - (k % h), r = Math.min(n, l + h)
      if (l === k) sparse[l] += x
      else {
        const u = x / BigInt(r - l)
        sparse[l] += BigInt(r - k) * u
        sparse[r] += BigInt(k - l) * u
      }
    }
    check(sparse.reduce((x, y) => x + y) === total * mult, 'mass')
    check(sparse.filter(x => x).length <= b + 1, 'size')
    for (const [j, row] of costs.entries()) {
      const x = sparse.reduce((v, p, k) => v + p * BigInt(row[k]), 0n)
      const t = total * mult
      check(x * BigInt(den) <= t * (BigInt(num * row[j]) + BigInt(h * h * den)), 'cell')
    }
  }
}

function terraces() {
  let restricted = 0, cells = 0
  const claims = []
  for (const n of [1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 16, 24, 32]) {
    const costs = physical(n, true)
    check(JSON.stringify(physical(n, false)) === JSON.stringify(costs), 'meeting effect')
    const solution = saddle(costs)
    coarsen(costs, solution)
    cells += n
    if (n <= 9) {
      const restrictedValues = limits(costs, solution)
      restricted += (1 << (n + 1)) - 1
      if (n === 3 || n === 9) claims.push({...solution, restrictedValues})
    }
  }
  return {restricted, cells, claims}
}

export { terraces }
