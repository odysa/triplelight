import { check, Search, settled } from './model.mjs'

// One global account per key and atom. A live head keeps just a layer and
// a single amount. Skipping a layer is permanent, even after a switch.
class Accounts {
  constructor(shape) {
    this.shape = shape
    this.budgets = new Map()
    this.heads = new Map()
    this.payments = [] // proof audit only
  }
  bid(r, search) {
    const v = search.head
    if (!this.budgets.has(v)) {
      const limits = this.shape(v).map(([j, amount]) => {
        check([j, amount, j * amount].every(x => Number.isSafeInteger(x) && x > 0), 'atom')
        return {j, amount, left: j * amount}
      })
      check(limits.length > 0, 'empty envelope')
      this.budgets.set(v, limits)
    }
    const atoms = this.budgets.get(v)
    let state = this.heads.get(r)
    if (!state) {
      state = {v, layer: 0, spent: 0}
      this.heads.set(r, state)
    }
    check(state.v === v, 'moved unfinished head')
    while (state.layer < atoms.length) {
      const a = atoms[state.layer]
      const due = Math.min(a.amount - state.spent, a.left)
      if (due > 0) {
        return {due, pay: d => {
          check(d > 0 && d <= due, 'overpayment')
          this.payments.push({v, r, rank: search.events.length + 1, layer: state.layer, d})
          a.left -= d
          state.spent += d
        }}
      }
      state.layer++
      state.spent = 0
    }
    return {due: 0}
  }
}

function race(g, meeting, shape, rotate) {
  const accounts = new Accounts(shape)
  const live = new Map(g.roots.map(r => [r, new Search(r, g)]))
  const log = []
  let from = 0, ties = 0, free = 0
  for (;;) {
    let selected
    for (let i = 0; i < g.demands.length; i++) {
      const pos = (i + from) % g.demands.length
      const pair = g.demands[pos]
      if (!settled(live.get(pair[0]), live.get(pair[1]), meeting)) {
        selected = pair
        if (rotate) from = (pos + 1) % g.demands.length
        break
      }
    }
    if (!selected) break
    const bid = r => accounts.bid(r, live.get(r))
    const offers = selected.map(bid)
    const delta = Math.min(...offers.map(o => o.due))
    if (delta > 0) for (const o of offers) o.pay(delta)
    const ready = selected.filter(r => bid(r).due === 0)
    check(delta > 0 || ready.length > 0, 'stall')
    if (ready.length === 2) ties++
    if (delta === 0) free += ready.length
    for (const r of ready) {
      const s = live.get(r)
      accounts.heads.delete(r)
      s.deliver()
      log.push([r, ...s.events.at(-1)])
    }
  }
  const lengths = new Map([...live].map(([r, s]) => [r, s.events.length]))
  return {lengths, log, accounts, ties, free}
}

export { race }
