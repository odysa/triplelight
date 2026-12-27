import {check, uses} from './model.mjs'
import {race} from './race.mjs'

// Exact rational checks with H=(C_j+C_m)/2. Real charges are measured
// in halves and service in eighths. u/4 is the mixing weight.
function prices(m,j,u) {
  const b2 = m+j, z8 = 2*(4-u)+u*b2
  const low = k => 2*Math.min(k,1)
  const high = k => Math.min(k,j)+Math.min(k,m)
  const shape = f => f
    ? [[1,2*(4-u)], [j,u], [m,u]].filter(([,weight]) => weight)
    : [[j,4],[m,4]]
  function verify(f,k,b,net) {
    const [a,c] = f ? [low,high] : [high,low]
    check(8*a(k) <= (8+z8)*a(b)+2*net, 'world F')
    check(z8*c(k) <= (z8+2*b2*b2)*c(b)+b2*net, 'world R')
  }
  return {shape, verify}
}

// Minimum possible O-I from the payment inequalities and nonnegativity.
// The hinge at I=A(k) matters when the comparator has more copies.
export function scalarChecks() {
  let total = 0
  for (let m = 1; m <= 16; m++) for (let j = 1; j <= m; j++) {
    for (let u = 0; u <= 4; u++) for (const f of [false,true]) {
      const {shape,verify} = prices(m,j,u)
      const amount = k => shape(f).reduce((s,[c,w]) => s+w*Math.min(c,k),0)
      for (let k = 0; k <= m+1; k++) for (let b = 0; b <= m+1; b++) {
        verify(f,k,b,Math.max(0,amount(k)-amount(b))-amount(b))
        total++
      }
    }
  }
  return total
}

export function frontiers(g,model,meeting,m,plans) {
  let runs = 0
  for (const j of [1,m]) for (const u of [0,1,2,3,4]) {
    const {shape,verify} = prices(m,j,u)
    const forward = v => v.startsWith('f/')
    const {lengths,accounts} = race(g,meeting,v => shape(forward(v)),u%2 === 0)
    const online = uses(model,lengths)
    for (const plan of plans) {
      const net = new Map()
      let excess = 0
      for (const {v,r,rank,d} of accounts.payments) {
        const delta = rank <= plan.lengths.get(r) ? -d : d
        net.set(v,(net.get(v) ?? 0)+delta)
        excess += delta
      }
      check(excess <= 0, 'payments outside the comparator')
      const keys = new Set([...net.keys(), ...online.keys(), ...plan.counts.keys()])
      for (const key of keys) verify(forward(key),online.get(key) ?? 0,
        plan.counts.get(key) ?? 0,net.get(key) ?? 0)
    }
    runs++
  }
  return runs
}
