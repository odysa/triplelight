import { check, graph, inspect, feasible, sum, uses } from './model.mjs'
import { race } from './race.mjs'
import { worst } from './cut.mjs'

// Negative pairs in two disconnected components. Keep vertex numbers
// unchanged when shortening either chain. Unused labels are unobservable.
function twin(pairs, x, left = x, right = x, product = false) {
  const n = 2 * pairs + x + 1
  const f = 2 * pairs, r = f + (x + 1) / 2
  check([left, right, x].every(a => a >= 1 && a <= x && a % 2 === 1), 'length')
  const edges = [], demands = []
  for (let i = 0; i < pairs; i++) {
    edges.push([i, f], [r, i + pairs])
    if (product) {
      for (let j = 0; j < pairs; j++) demands.push([i, j + pairs])
    } else {
      demands.push([i, i + pairs])
    }
  }
  for (let j = 0; j < (left - 1) / 2; j++) edges.push([f + j, f + j + 1])
  for (let j = 0; j < (right - 1) / 2; j++) edges.push([r + j + 1, r + j])
  return graph(n, edges, demands)
}

function separation(m, x) {
  const n = 2 * m - 1
  const g = twin(n, x)
  const observed = race(g, true, () => [[m, 1]], true)
  check([...observed.lengths.values()].every(z => z === x + 2), 'paired ties')
  const result = worst(inspect(g, true), observed.lengths, m)
  const paid = (m + 1) * x + 4 * n, best = x + 2 * n
  check(result.a * best === paid * result.b, 'asymmetric price')
  return {m, pairs: n, x, paid, best, limit: m + 1, cuts: result.steps}
}

// Try both parities and both roles. The policy parameters are fixed before
// the graph truncation. They do not encode the realized tariff.
function completion(m, x, speed, favor, rotate, product = false) {
  const n = product ? m : 2 * m - 1
  const shape = v => [[m, v.startsWith(favor) ? 1 : speed]]
  const execute = g => race(g, true, shape, rotate)
  const g = twin(n, x, x, x, product)
  const first = execute(g)
  const ranks = role => [...first.lengths].filter(([r]) => (r < g.n) === (role === 'f'))
    .map(([, length]) => length)
  const complete = a => a.filter(t => t === x + 2).length
  const high = complete(ranks('f')) >= m ? 'f' : 'r'
  const low = high === 'f' ? 'r' : 'f'
  check(complete(ranks(high)) >= m, 'missing majority')
  const y = Math.max(0, ...ranks(low).map(z => z - 2))
  const shorten = y === x ? x : y + 1 + (y % 2)
  const graph = high === 'f' ? twin(n, x, x, shorten, product) : twin(n, x, shorten, x, product)
  const next = execute(graph)
  const history = r => JSON.stringify([r.log, r.accounts.payments, [...r.accounts.heads]])
  check(history(first) === history(next), 'suffix changed the observable history')
  const model = inspect(graph, true)
  const other = new Map(model.roots.map(r => [r, (r < g.n) === (low === 'f') ? shorten + 2 : 0]))
  check(feasible(model, next.lengths) && feasible(model, other), 'suffix proof')
  const bill = lengths => sum(uses(model, lengths),
    ([v, k]) => Math.min(k, v.startsWith(high) ? m : 1))
  const a = bill(next.lengths), b = bill(other)
  check(a >= m * x + y + 2 * n && b === shorten + 2 * n, 'witness charges')
  check((a - b) * (x + 2 + 2 * n) >= b * (m * x - 2), 'finite ratio')
  return [high, y === x ? 'same' : y === 0 ? 'zero' : y % 2 ? 'odd' : 'even']
}

// Complete demand products force one whole shore even at a hard visitor cap.
// At a negative pair the partial ranks below exhaustion cannot settle it.
function products() {
  let masks = 0, covers = 0, histories = 0
  const x = 9
  for (let m = 1; m <= 8; m++) {
    const g = twin(m, x, x, x, true)
    const model = inspect(g, true)
    const all = new Map(model.roots.map(r => [r, x + 2]))
    check(g.demands.length === m * m && model.clauses.length === m * m, 'product')
    check(Math.max(...uses(model, all).values()) === m, 'visitor cap')
    const cost = (visits, high) => sum(visits,
      ([v, k]) => v.startsWith(high) ? k : 1)
    const high = m * x + 2 * m, low = x + 2 * m
    let deterministic = Infinity, mixed = Infinity
    for (let mask = 0; mask < 4 ** m; mask++) {
      const plan = new Map(model.roots.map((r, i) => [r, (mask >> i) & 1 ? x + 2 : 0]))
      const whole = reverse => model.roots.every(r => (r >= g.n) !== reverse || plan.get(r) > 0)
      const ok = feasible(model, plan)
      check(ok === (whole(false) || whole(true)), 'incomplete shore')
      masks++
      if (!ok) continue
      covers++
      const visits = uses(model, plan)
      const a = cost(visits, 'f'), b = cost(visits, 'r')
      deterministic = Math.min(deterministic, Math.max(a, b))
      mixed = Math.min(mixed, a + b)
    }
    check(deterministic === high && mixed === high + low, 'price swap')
    for (const side of ['f', 'r']) {
      for (const speed of [1, 2, 9, 1024]) {
        for (const rotate of [false, true]) {
          completion(m, x, speed, side, rotate, true)
          histories++
        }
      }
    }
  }
  return {masks, covers, histories}
}

function lower() {
  const counts = {f: 0, r: 0, same: 0, zero: 0, odd: 0, even: 0}
  const choices = [1, 2, 3, 4, 8]
  for (const m of choices) {
    for (const x of [3, 5, 9, 17, 33]) {
      for (const speed of [1, 2, 3, 4, 5, 9, 1024]) {
        for (const favor of ['f', 'r']) {
          for (const rotate of [false, true]) {
            const [role, code] = completion(m, x, speed, favor, rotate)
            counts[role]++
            counts[code]++
          }
        }
      }
    }
  }
  check(Object.values(counts).every(x => x > 0), 'missing closure class')
  return {counts, products: products(), comparisons: choices.map(m => separation(m, 101))}
}

export { lower, twin }
