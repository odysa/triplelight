import { check } from './model.mjs'

// A small exact control for max c.x subject to Ax <= b, x >= 0, b >= 0.
// Keep a common positive denominator for the dictionary. Accept an optimum
// only after exact checks on the primal and dual witnesses.
class Linear {
  constructor() {
    this.cost = []
    this.rows = []
  }
  variable(c = 0) {
    return this.cost.push(BigInt(c)) - 1
  }
  le(items, b = 0) {
    check(b >= 0, 'control needs a feasible origin')
    const row = new Map()
    for (const [v, a] of items) row.set(v, (row.get(v) ?? 0n) + BigInt(a))
    this.rows.push([row, BigInt(b)])
  }
  eq(items) {
    this.le(items)
    this.le(items.map(([v, a]) => [v, -a]))
  }
  solve() {
    const n = this.cost.length, m = this.rows.length
    const outside = this.cost.map((_, i) => i)
    const basis = this.rows.map((_, i) => n + i)
    const a = this.rows.map(([row, b]) => [...outside.map(j => row.get(j) ?? 0n), b])
    a.push([...this.cost.map(x => -x), 0n])
    let d = 1n, pivots = 0
    for (;;) {
      let j = -1
      for (let k = 0; k < n; k++) {
        if (a[m][k] < 0n && (j < 0 || outside[k] < outside[j])) j = k
      }
      if (j === -1) break
      let r = -1
      for (let i = 0; i < m; i++) {
        if (a[i][j] <= 0n) continue
        const delta = r < 0 ? -1n : a[i][n] * a[r][j] - a[r][n] * a[i][j]
        if (delta < 0n || (delta === 0n && basis[i] < basis[r])) r = i
      }
      check(r >= 0 && ++pivots < 5000, 'unexpected unbounded or long control')
      const pivot = a[r][j]
      for (let i = 0; i <= m; i++) {
        if (i === r) continue
        const coeff = a[i][j]
        if (!coeff && pivot === d) continue
        for (let k = 0; k <= n; k++) {
          if (k === j) continue
          const value = pivot * a[i][k] - coeff * a[r][k]
          check(value % d === 0n, 'inexact pivot')
          a[i][k] = value / d
        }
        a[i][j] = -coeff
      }
      a[r][j] = d
      d = pivot
      const saved = outside[j]
      outside[j] = basis[r]
      basis[r] = saved
    }
    const x = Array(n).fill(0n), dual = Array(m).fill(0n)
    basis.forEach((v, i) => { if (v < n) x[v] = a[i][n] })
    outside.forEach((v, j) => { if (v >= n) dual[v - n] = a[m][j] })
    const value = this.certify(x, dual, d)
    return {x, dual, d, value, pivots}
  }
  certify(x, dual, d) {
    check(d > 0n && x.every(v => v >= 0n) && dual.every(v => v >= 0n), 'negative witness')
    const prices = Array(x.length).fill(0n)
    let upper = 0n
    this.rows.forEach(([row, b], i) => {
      let activity = 0n
      for (const [v, a] of row) {
        activity += a * x[v]
        prices[v] += dual[i] * a
      }
      check(activity <= b * d, 'invalid primal vector')
      upper += dual[i] * b
    })
    let lower = 0n
    this.cost.forEach((c, v) => {
      check(prices[v] >= c * d, 'invalid dual prices')
      lower += c * x[v]
    })
    check(lower === upper, 'primal and dual values differ')
    return lower
  }
}

export { Linear }
