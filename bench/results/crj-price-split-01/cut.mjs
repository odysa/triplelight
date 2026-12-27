import { check, feasible, sum, uses } from './model.mjs'

// Small independent Edmonds-Karp cut. Retain the original capacities to
// check the partition returned by the final residual search.
function mincut(nodes, arcs) {
  const graph = Array.from({length: nodes}, () => [])
  for (const [u, v, cap] of arcs) {
    check(Number.isSafeInteger(cap) && cap > 0, 'capacity')
    const a = {from: u, to: v, cap}, b = {from: v, to: u, cap: 0}
    a.next = b
    b.next = a
    graph[u].push(a)
    graph[v].push(b)
  }
  let value = 0
  for (;;) {
    const queue = [0], incoming = Array(nodes).fill(null)
    incoming[0] = true
    for (const v of queue) {
      for (const edge of graph[v]) {
        if (edge.cap && !incoming[edge.to]) {
          incoming[edge.to] = edge
          queue.push(edge.to)
        }
      }
    }
    if (!incoming[1]) {
      const sourceSide = incoming.map(Boolean)
      const crosses = ([u, v]) => sourceSide[u] && !sourceSide[v]
      check(value === sum(arcs.filter(crosses), x => x[2]), 'dual gap')
      return {sourceSide, value}
    }
    let amount = Infinity
    const path = []
    for (let v = 1; v !== 0; v = incoming[v].from) {
      path.push(incoming[v])
      amount = Math.min(amount, incoming[v].cap)
    }
    value += amount
    for (const e of path) {
      e.cap -= amount
      e.next.cap += amount
    }
  }
}

// At ratio p/q a key with online multiplicity k costs its comparator
// min(p b, p + q (min(k,m)-[k>0])) in the transformed problem.
function gap(model, counts, m, p, q) {
  const {n, streams, clauses} = model
  const hard = 1 + p * sum(streams.values(), s => s.events.length)
  let nodes = 2
  const limits = new Map(), hubs = new Map(), arcs = []
  for (const [r, {events}] of streams) {
    const f = r < n
    const a = [null]
    for (const [v] of events) {
      const threshold = nodes++
      if (a.length > 1) {
        const prev = a.at(-1)
        arcs.push(f ? [prev, threshold, hard] : [threshold, prev, hard])
      }
      a.push(threshold)
      if (!hubs.has(v)) {
        const k = counts.get(v) ?? 0
        const cap = p + q * (Math.min(m, k) - Number(k > 0))
        const hub = nodes++
        hubs.set(v, hub)
        arcs.push(f ? [0, hub, cap] : [hub, 1, cap])
      }
      const h = hubs.get(v)
      arcs.push(f ? [h, threshold, p] : [threshold, h, p])
    }
    limits.set(r, a)
  }
  for (const {s, t, x, y} of clauses) {
    arcs.push([limits.get(s)[x], limits.get(t)[y], hard])
  }
  const {sourceSide, value} = mincut(nodes, arcs)
  check(value < hard, 'infeasible cut')
  const lengths = new Map()
  for (const [r, a] of limits) {
    const selected = a.slice(1).map(x => sourceSide[x] === (r >= n))
    const length = selected.filter(Boolean).length
    check(selected.slice(0, length).every(Boolean), 'closure')
    lengths.set(r, length)
  }
  check(feasible(model, lengths), 'uncertified purchase')
  const comparator = uses(model, lengths)
  let a = 0, b = 0, online = 0
  const high = new Set()
  for (const v of hubs.keys()) {
    const k = Math.min(m, counts.get(v) ?? 0)
    const c = Math.min(m, comparator.get(v) ?? 0)
    online += k
    if (q * k - p * c >= q * Number(k > 0) - p * Number(c > 0)) {
      high.add(v)
      a += k
      b += c
    } else {
      a += Number(k > 0)
      b += Number(c > 0)
    }
  }
  check(q * a - p * b === q * online - value, 'wrong price witness')
  return {a, b, high, lengths}
}

function worst(model, lengths, m) {
  check(Number.isSafeInteger(m) && m >= 1 && feasible(model, lengths), 'schedule')
  if (!model.clauses.length) return null
  const counts = uses(model, lengths)
  let p = 1, q = 1, steps = 0
  for (;;) {
    const w = gap(model, counts, m, p, q)
    steps++
    check(w.b > 0 && w.a * q >= w.b * p, 'lost bracket')
    if (w.a * q === w.b * p) return {...w, steps}
    check(steps === 1 || w.b < q, 'ratio slope')
    p = w.a
    q = w.b
  }
}

export { worst }
