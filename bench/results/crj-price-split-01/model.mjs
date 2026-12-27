// Tiny exact controls. This online cursor knows the key before the reply.
// The graph discloses neither a row length nor an implicit end with its last edge.
function check(ok, message) {
  if (!ok) throw Error(message)
}

function key(role, vertex, previous) {
  return [role, vertex, previous].join('/')
}

function graph(n, edges, pairs) {
  const adj = Array.from({length: 2 * n}, () => [])
  for (const [u, v] of edges) {
    check(0 <= u && u < n && 0 <= v && v < n, 'endpoint')
    adj[u].push(v)
    adj[v + n].push(u)
  }
  for (const row of adj) {
    row.sort((a, b) => a - b)
    check(new Set(row).size === row.length, 'duplicate RDF triple')
  }
  const demands = pairs.map(([s, t]) => [s, n + t])
  const roots = [...new Set(demands.flat())]
  const row = (r, vertex) => adj[(r >= n ? n : 0) + vertex]
  const reply = (r, vertex, after) => row(r, vertex).find(x => x > after) ?? null
  return {n, roots, demands, row, reply}
}

class Search {
  constructor(r, {n, reply}) {
    this.role = r >= n ? 'r' : 'f'
    this.seed = r % n
    this.lookup = (v, p) => reply(r, v, p)
    this.pending = [this.seed]
    this.discovered = new Set(this.pending)
    this.index = 0
    this.previous = -1
    this.hits = new Set()
    this.events = []
  }
  get finished() {
    return this.index === this.pending.length
  }
  get head() {
    check(!this.finished, 'exhausted key')
    return key(this.role, this.pending[this.index], this.previous)
  }
  deliver() {
    const id = this.head
    const x = this.lookup(this.pending[this.index], this.previous)
    this.events.push([id, x])
    if (x === null) {
      this.previous = -1
      this.index++
    } else {
      this.previous = x
      this.hits.add(x)
      if (!this.discovered.has(x)) {
        this.discovered.add(x)
        this.pending.push(x)
      }
    }
  }
}

function settled(f, r, meeting) {
  if (f.finished || r.finished || f.hits.has(r.seed) || r.hits.has(f.seed)) return true
  if (meeting) for (const v of f.hits) if (r.hits.has(v)) return true
  return false
}

// The offline inspector independently enumerates all occurrences on each role.
// First-hit ranks include discoveries returning to the seed.
function inspect(g, meeting) {
  const streams = new Map()
  for (const r of g.roots) {
    const queue = [r % g.n], visited = new Set(queue), hits = new Map(), events = []
    const role = r < g.n ? 'f' : 'r'
    for (const v of queue) {
      let last = -1
      for (const w of g.row(r, v)) {
        events.push([key(role, v, last), w])
        if (!hits.has(w)) hits.set(w, events.length)
        if (!visited.has(w)) {
          visited.add(w)
          queue.push(w)
        }
        last = w
      }
      events.push([key(role, v, last), null])
    }
    streams.set(r, {events, hits})
  }
  const clauses = []
  for (const [s, t] of g.demands) {
    const f = streams.get(s), r = streams.get(t)
    const a = f.hits.get(t - g.n) ?? f.events.length
    const b = r.hits.get(s) ?? r.events.length
    const menu = [[a, 0], [0, b]]
    if (meeting) {
      for (const [v, x] of f.hits) {
        if (r.hits.has(v)) menu.push([x, r.hits.get(v)])
      }
    }
    menu.sort(([x, y], [a, b]) => x - a || y - b)
    let previous = menu[0][1]
    for (const [x, y] of menu) {
      if (y >= previous) continue
      clauses.push({s, t, x, y: previous})
      previous = y
    }
  }
  return {n: g.n, roots: g.roots, streams, clauses}
}

function feasible({clauses}, lengths) {
  return clauses.every(({s, t, x, y}) => lengths.get(s) >= x || lengths.get(t) >= y)
}

function uses({streams}, lengths) {
  const counts = new Map()
  for (const [r, {events}] of streams) {
    const count = lengths.get(r)
    check(Number.isInteger(count) && count >= 0 && count <= events.length, 'prefix')
    for (let i = 0; i < count; i++) {
      const v = events[i][0]
      counts.set(v, (counts.get(v) ?? 0) + 1)
    }
  }
  return counts
}

function sum(items, term = x => x) {
  let result = 0
  for (const x of items) result += term(x)
  check(Number.isSafeInteger(result), 'arithmetic')
  return result
}

function relation(n, mask) {
  const rows = []
  for (let s = 0; s < n; s++) {
    for (let t = 0; t < n; t++) {
      if (mask & (1 << (s * n + t))) rows.push([s, t])
    }
  }
  return rows
}

export { relation, check, feasible, graph, inspect, sum, uses, settled, Search }
