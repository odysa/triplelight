import { check, graph, inspect, Search } from './model.mjs'

// A marker arrives last at its depth even in a partly filled tree.
function family(counts, sizes, k) {
  const edges = [], tests = new Map(), shared = new Map(), switches = []
  let n = 0
  const ids = count => Array.from({length: count}, () => n++)
  const [f, r] = counts.map((count, side) => {
    const w = sizes[side], d = Math.log2(count), h = Math.floor(Math.log2(w))
    const arc = (x, y) => edges.push(side ? [y, x] : [x, y])
    const entries = Array.from({length: k + 1}, () => ids(count))
    for (let j = 0; j <= k; j++) {
      const heap = ids(w)
      const merge = [heap[0], ...ids(2*count-2)]
      for (let i = 0; i < w; i++) {
        shared.set(heap[i], [side, j])
        if (i) arc(heap[(i-1) >> 1], heap[i])
      }
      for (let i = 1; i < merge.length; i++) arc(merge[i], merge[(i-1) >> 1])
      for (const [i, entry] of entries[j].entries()) {
        const path = ids(d+h+1), test = path.at(-1)
        arc(entry, merge[count-1+i])
        arc(entry, path[0])
        for (let a = 1; a < path.length; a++) arc(path[a-1], path[a])
        tests.set(test, [side, j, i])
        if (j === k) continue
        const [a,b,c,z] = ids(4)
        arc(a,c)
        arc(b,z)
        const link = [test, entries[j+1][i]]
        switches.push({side, j, i, yes:side ? link.reverse() : link, no:[a,b]})
      }
    }
    return entries[0]
  })
  const queries = r.map((v,i) => [f[i % f.length], v])
  return bit => {
    const active = switches.map(({side,j,i,yes,no}) => bit(side,j,i) ? yes : no)
    const g = graph(n, edges.concat(active), queries)
    checkDegree(g, edges.length + switches.length)
    const model = inspect(g, true)
    check(model.clauses.length === queries.length, 'clause count')
    for (const {s,t,x,y} of model.clauses) {
      check(x === model.streams.get(s).events.length &&
        y === model.streams.get(t).events.length, 'a path between components')
    }
    return [f, r].map((roots,side) => roots.map((id,i) => {
      const root = side ? n + id : id
      const cursor = new Search(root,g), stages = []
      let j = 0, paid = 0, events = []
      while (!cursor.finished) {
        const v = cursor.pending[cursor.index]
        const first = cursor.previous === -1
        cursor.deliver()
        const [key,reply] = cursor.events.at(-1)
        events.push([key,reply])
        if (shared.has(v)) {
          const [role,stage] = shared.get(v)
          check(side === role && j === stage, 'wrong tree')
          paid++
        }
        if (!tests.has(v)) continue
        const [role,stage,owner] = tests.get(v)
        check(side === role && j === stage && owner === i, 'wrong test')
        check(paid === 2*sizes[side]-1, 'test before the full tree')
        const pass = j < k && bit(side,j,i)
        if (first) check(pass === (reply !== null), 'test reply')
        if (reply !== null) continue
        const d = Math.log2(roots.length), h = Math.floor(Math.log2(sizes[side]))
        check(events.length === paid+4*d+2*h+4+Number(pass), 'private accounting')
        stages.push({events, pass})
        events = []
        paid = 0
        j++
      }
      check(!events.length && !stages.at(-1).pass, 'bad terminal')
      const offline = model.streams.get(root)
      check(JSON.stringify(offline.events) === JSON.stringify(cursor.events), 'FIFO disagreement')
      return stages
    }))
  }
}

function checkDegree(g, total) {
  const incoming = new Int32Array(g.n)
  let count = 0
  for (let v = 0; v < g.n; v++) {
    const row = g.row(0,v)
    check(row.length <= 2, 'out-degree')
    count += row.length
    for (const u of row) check(++incoming[u] <= 2, 'in-degree')
  }
  const queue = Array.from(incoming.keys()).filter(v => !incoming[v])
  for (const v of queue) {
    for (const u of g.row(0,v)) if (!--incoming[u]) queue.push(u)
  }
  check(queue.length === g.n && total === count, 'graph shape')
}

// Compare entire common prefixes. The changed test is the last edge
// followed by its own END on the long tape, a single END on the short.
function coupled(before, after, side, layer) {
  for (const [s,group] of before.entries()) {
    for (const [i,tape] of group.entries()) {
      const post = after[s][i]
      const limit = side === s ? Math.min(tape.length, layer+1) : tape.length
      check(post.length === limit, 'wrong cut length')
      for (const [j,{events,pass}] of post.entries()) {
        const old = tape[j]
        const stops = s === side && layer === j && old.pass
        check(events.length + Number(stops) === old.events.length, 'length mismatch')
        check(pass === (old.pass && !stops), 'bad survival')
        for (const [at,[key,reply]] of events.entries()) {
          const [head,value] = old.events[at]
          check(key === head, 'visible key changed')
          if (stops && at+1 === events.length) {
            check(reply === null && value !== null, 'hidden cut has no effect')
          } else check(reply === value, 'early disclosure')
        }
      }
    }
  }
}

// Exhaust all small continuation tables. Include references that do not
// have a deep request or that reveal a continuation on the first test.
function allBits(star) {
  const k = 2, make = family([star ? 1 : 2, 2], [1,6], k)
  const total = 1 << (star ? 4 : 8)
  let deep = 0
  for (let mask = 0; mask < total; mask++) {
    const bit = (s,j,i) => (star && s === 0) || !!(mask & (1 << (4*(1-s) + 2*j + i)))
    const model = make(bit)
    if (model[1].some((t,i) => t.length > k && model[0][star ? 0 : i].length > k)) deep++
    for (const side of [0,1]) for (const j of [0,1]) {
      coupled(model, make((s,b,i) => (s !== side || j !== b) && bit(s,b,i)), side, j)
    }
  }
  check(deep === (star ? 7 : 31), 'surviving demand count')
  return {total, deep, cuts:4*total}
}

function* words(f, r, prefix = []) {
  if (!f && !r) yield prefix
  if (f) yield* words(f-1,r,prefix.concat(0))
  if (r) yield* words(f,r-1,prefix.concat(1))
}

// Deliver a stage in increasing root order, measuring only through the
// first successful test. A stopping prefix can include failed tests.
function priceStage(tapes, j, cap, width, needed) {
  const counts = new Map()
  let trials = 0
  for (const tape of tapes) {
    if (!tape[j]) continue
    trials++
    const {events,pass} = tape[j]
    // Do not charge the first changed reply for a successful test.
    const prefix = pass ? events.slice(0,-2) : events
    for (const [key] of prefix) counts.set(key,(counts.get(key) ?? 0) + 1)
    if (pass) {
      check(trials === needed, 'lucky test')
      let amount = 0, repeated = 0
      for (const n of counts.values()) {
        amount += Math.min(cap,n)
        if (n >= needed) repeated++
      }
      check(repeated >= width && amount >= width * cap, 'undercharge')
      return amount
    }
  }
  throw Error('missing success')
}

function sample(star, m, t, stats) {
  const counts = [star ? 1 : 16,16], k = 2*t
  const sizes = [star && m > 1 ? 9 : 6,6], widths = sizes.map(w => 2*w-1)
  const bit = (s,j,i) => (star && s === 0) || i >= (j+1)*(m-1)
  const make = family(counts, sizes, k)
  const model = make(bit)
  check(model.every(group => group.at(-1).length === k+1), 'no deep demand')
  const caps = [star ? 1 : m,m]
  const prices = model.map((group,s) => {
    return Array.from({length:k}, (_,j) => {
      const cut = make((side,b,i) => (s !== side || j !== b) && bit(side,b,i))
      coupled(model,cut,s,j)
      stats.cuts++
      const need = caps[s]
      return [1,need].map(cap => priceStage(group,j,cap,widths[s],need))
    })
  })
  for (const word of words(t,t)) {
    let area = 0
    for (const s of [0,1]) {
      const other = 1-s, positions = [0,0]
      let charged = 0
      for (const next of word) {
        charged += prices[next][positions[next]++][Number(next === other)]
        if (next === s) {
          const b = positions[other]
          area += b
          check(charged >= widths[s]*positions[s] + caps[other]*widths[other]*b, 'letter')
        }
      }
      // The high side might win alone before any low-side success.
      const oneSide = prices[other].reduce((a,entry) => a+entry[1],0)
      check(oneSide >= t*(widths[s]+widths[other]*caps[other]), 'unseen cuts')
    }
    check(area === t*t, 'cross count')
    stats.words++
  }
}

export function traps() {
  const stats = {matching:allBits(false), star:allBits(true), cuts:0, words:0}
  for (const star of [false,true]) for (const m of [1,2,3]) {
    for (const t of [1,2,3]) sample(star,m,t,stats)
  }
  return stats
}
