import { check, inspect, graph, sum, Search } from './model.mjs'
import { Linear } from './simplex.mjs'

// General support obstruction. Verify a real negative FIFO graph at n=4
// and closed-form arithmetic for larger n, without constructing n^2 plans.
function parameters(n) {
  const x = 900 * (n - 1), u = 750 * (n - 1), l = x + 4
  const d = n * (74 * n - 84)
  const q = Array.from({length: n}, (_, i) => 390 * (n - 1) - 30 * i)
  check(n >= 4 && n % 2 === 0 && 5 * x === 6 * u, 'size')
  check(d * u === sum(q, p => 10 * p * (u - p) - 2 * l * u), 'constant charge')
  check(2 * d + n * (4 * l + u) <= 5 * n * x, 'comparator cost')
  for (const p of q) {
    // Signed coefficients A and B in units of 30X.
    check(14 * x - 30 * p >= x, 'positive deviation')
    check(2 * x - 30 * (u - 2 * p) >= x, 'negative deviation')
  }
  return {x, u, l, d, q}
}

function negativeGraph(n) {
  const {x, u, l, d, q} = parameters(n)
  const edges = [], pairs = [], groups = []
  let size = 0
  function side(replies, reverse, doubled) {
    const link = (a, b) => edges.push(reverse ? [b, a] : [a, b])
    const base = size++
    let last = base
    while (replies >= 3) {
      link(last, size)
      last = size++
      replies -= 2
    }
    if (replies === 2) link(last, last)
    if (!doubled) return [base]
    const roots = [size++, size++]
    for (const r of roots) link(r, base)
    return roots
  }
  for (const p of q) {
    const xf = side(l + u - p, false, false)
    const xr = side(x, true, true)
    const yf = side(x, false, true)
    const yr = side(l + p, true, false)
    for (const r of xr) pairs.push([xf[0], r])
    groups.push({xf, xr, yf, yr})
    for (const g of groups) {
      for (const f of g.yf) for (const r of [...xr, ...yr]) pairs.push([f, r])
    }
  }
  const f = side(d, false, false)[0], r = side(d, true, false)[0]
  pairs.push([f, r])
  const g = graph(size, edges, pairs)
  const reverse = v => size + v
  groups.forEach(t => {
    t.xr = t.xr.map(reverse)
    t.yr = t.yr.map(reverse)
  })
  return {g, groups, f, r: reverse(r), edges: edges.length}
}

// Each coordinate's two sides and the constant demand are disjoint.
// Count shared and private positions from each *actual* search.
function exercise(n) {
  const {x, u, l, d, q} = parameters(n)
  const {g, groups, f, r, edges} = negativeGraph(n)
  const truth = inspect(g, true), owner = new Set()
  check(truth.clauses.length === 2 * n + 3 * n * (n + 1) + 1, 'pair inventory')
  for (const clause of truth.clauses) {
    check(clause.x === truth.streams.get(clause.s).events.length &&
      clause.y === truth.streams.get(clause.t).events.length, 'positive witness')
  }
  function charge(roots, cost, extra = 0) {
    const counts = new Map()
    for (const root of roots) {
      const walk = new Search(root, g)
      for (const [id, reply] of truth.streams.get(root).events) {
        check(walk.head === id, 'head')
        walk.deliver()
        check(walk.events.at(-1)[1] === reply, 'reply')
        counts.set(id, 1 + (counts.get(id) ?? 0))
      }
      check(walk.finished, 'suffix')
    }
    check(counts.size === cost && sum(counts.values()) === cost + extra, 'bill')
    for (const id of counts.keys()) {
      check(!owner.has(id), 'aliased roles')
      owner.add(id)
    }
  }
  charge([f], d)
  charge([r], d)
  groups.forEach(({xf, xr, yf, yr}, i) => {
    charge(xf, l + u - q[i])
    charge(xr, l, x)
    charge(yf, l, x)
    charge(yr, l + q[i])
  })

  // Exhaust every subset of reverse roots. Forward completions beyond
  // the least required set cannot obstruct the projection.
  const rev = g.roots.filter(k => k >= g.n)
  const bit = new Map(rev.map((v, k) => [v, 1 << k]))
  const plans = new Set()
  for (let mask = 0; mask < (1 << rev.length); mask++) {
    const required = new Set()
    const hit = v => Boolean(mask & bit.get(v))
    for (const c of truth.clauses) if (!hit(c.t)) required.add(c.s)
    let active = false, xbits = 0, ybits = 0
    for (let i = n - 1; i >= 0; i--) {
      const {xf, xr, yf, yr} = groups[i]
      if (!xr.every(hit)) {
        xbits |= 1 << i
        active = true
        check(xf.every(v => required.has(v)), 'forward x')
      }
      active ||= !yr.every(hit)
      if (active) {
        ybits |= 1 << i
        check(yf.every(v => required.has(v)), 'forward y')
      }
    }
    check(hit(r) || required.has(f), 'constant pair')
    plans.add((ybits << n) | xbits)
  }

  // Solve the game over all endpoint assignments (not just the
  // comparator-specific witnesses), then every one-plan subgame.
  check(plans.size === (1 << (n + 1)) - 1, 'projection count')
  const lp = new Linear()
  const variables = [...plans].map(state => {
    const xs = state & ((1 << n) - 1), ys = state >> n
    check((xs & ~ys) === 0 && (ys & (ys + 1)) === 0, 'order')
    const completed = new Set([f])
    groups.forEach(({xf, xr, yf, yr}, i) => {
      for (const v of xs & (1 << i) ? xf : xr) completed.add(v)
      for (const v of ys & (1 << i) ? yf : yr) completed.add(v)
    })
    check(truth.clauses.every(c => completed.has(c.s) || completed.has(c.t)), 'menu')
    return {xs, ys, index: lp.variable(1), bad: false}
  })
  for (let mask = 0; mask < (1 << (2 * n)); mask++) {
    const price = variables.map(({xs, ys}) => {
      let bill = d + 2 * n * l
      for (let i = 0; i < n; i++) {
        bill += xs & (1 << i) ? u - q[i] : mask & (1 << i) ? x : 0
        bill += ys & (1 << i) ? mask & (1 << (i + n)) ? x : 0 : q[i]
      }
      return bill
    })
    const best = Math.min(...price)
    lp.le(price.map((bill, i) => [variables[i].index, bill]), best)
    price.forEach((bill, i) => {
      if (750 * (n - 1) * (5 * bill - 6 * best) >= best) variables[i].bad = true
    })
  }
  check(variables.every(v => v.bad), 'deterministic lower bound')
  const result = lp.solve()
  check(6n * result.value === 5n * result.d, 'exact equilibrium')
  const support = result.x.filter(v => v > 0n).length
  check(support === n + 1, 'support')
  return {vertices: g.n, edges, demands: g.demands.length, projections: 1 << rev.length,
    plans: plans.size, assignments: lp.rows.length, support}
}

function levels() {
  for (let n = 4; n <= 128; n += 2) parameters(n)
  return exercise(4)
}

export { levels }
