'use strict';

// Directly evaluate the paid depth rectangles for each certificate. This
// computes the pivot length by minimization, without round-by-round CRJ.
const seq = n => Array.from({length:n},(_,i)=>i);
const key = ([x,y]) => x+','+y;
const cmp = (a,b) => a<b ? -1 : a>b ? 1 : 0;
const policies = ['plain','projected',1,2,4,8];
const flip = ([x,y]) => [y,x];

function insist(p, message) {
  if (!p) throw Error(message);
}
function permutations(list) {
  if (!list.length) return [[]];
  return list.flatMap((x,i) =>
    permutations(list.filter((_,j)=>i!==j)).map(tail=>[x,...tail]));
}

function context(edges, demands) {
  const vertices=new Set(edges.concat(demands).flat());
  const side=[0,1].map(() => new Map([...vertices].map(v=>[v,[]])));
  for (let [x,y] of edges) {
    side[0].get(x).push(y);
    side[1].get(y).push(x);
  }
  for (let a of side) for (let row of a.values()) {
    row.sort(cmp);
    insist(new Set(row).size===row.length,'non-simple graph');
  }
  const core=new Set([...vertices].filter(v =>
    side.every(dir=>dir.get(v).some(w=>v!==w))));
  const roots=[0,1].map(i=>new Set(demands.map(d=>d[i])));
  function reach(s) {
    // Positive-length graph closure by fixed point on original arcs.
    const reached=new Set(side[0].get(s));
    let n;
    do {
      n=reached.size;
      for (let [x,y] of edges) if (reached.has(x)) reached.add(y);
    } while(n!==reached.size);
    return reached;
  }
  return {side,core,roots,demands,truth:new Map([...roots[0]].map(s=>[s,reach(s)]))};
}

function reader(graph,side,root,policy) {
  const trim=policy!=='plain';
  const k=typeof policy==='number'?policy:Infinity;
  const {core,roots,demands}=graph;
  const want=new Set(demands.filter(d=>d[side]===root).map(d=>d[side^1]));
  const first=new Map(), queued=new Set([root]), todo=[root];
  let w=0,balance=0;
  for (let v of todo) {
    for (let t of graph.side[side].get(v)) {
      if (trim && !core.has(t) && !roots[side^1].has(t)) continue;
      const eligible=!trim || ((core.has(t)||want.has(t)) &&
        (t!==root||want.has(t)) && (t!==v||v===root));
      if (eligible && !first.has(t)) {
        first.set(t,++w);
        if (first.size%k===0) balance=Math.min(3,balance+1);
        if ((!trim||core.has(t))&&!queued.has(t)) {
          queued.add(t);todo.push(t);
        }
      } else if (balance>0) balance--;
      else w++;
    }
    w++;
  }
  return {first,end:w};
}

function prepare(graph,policy,mixed) {
  const view=graph.roots.map((role,i)=>new Map([...role].map(x=>[x,reader(graph,i,x,policy)])));
  const certificates=new Map();
  for (const [x,y] of graph.demands) {
    const f=view[0].get(x),r=view[1].get(y);
    const hit=graph.truth.get(x).has(y);
    insist(hit===f.first.has(y) && hit===r.first.has(x),'wrong positive closure');
    const proof=hit ? [[f.first.get(y),0],[0,r.first.get(x)]] : [[f.end,0],[0,r.end]];
    if (mixed) for (const [v,t] of f.first) if (r.first.has(v)) {
      insist(hit,'false meeting');
      proof.push([t,r.first.get(v)]);
    }
    certificates.set(key([x,y]),proof);
  }
  function run(order) {
    const pos=graph.roots.map(role=>new Map([...role].map(x=>[x,0])));
    let rounds=0;
    const per=new Map();
    for (const ticket of order) {
      const [s,t]=ticket, id=key(ticket);
      const l=pos[0].get(s),r=pos[1].get(t);
      const delta=Math.min(...certificates.get(id).map(([a,b])=>Math.max(0,a-l,b-r)));
      insist(l+delta<=view[0].get(s).end && r+delta<=view[1].get(t).end,'past exhaustion');
      pos[0].set(s,l+delta);
      pos[1].set(t,r+delta);
      rounds+=delta;
      if (per.has(id)) insist(delta===0,'lost duplicate proof');
      else per.set(id,delta);
    }
    return {rounds,per};
  }
  return {run,view};
}

function conflict(p,q) {
  const index=new Map(q.map((d,i)=>[key(d),i]));
  for(let i=0;i<p.length;i++) for(let j=i+1;j<p.length;j++) {
    const x=p[i], y=p[j];
    if(index.get(key(x))<index.get(key(y))) continue;
    if(x[0]===y[0]) return [x[0],x[1],y[1],false];
    if(x[1]===y[1]) return [x[1],x[0],y[0],true];
  }
}

function guard([s,a,b,transpose],h,mixed) {
  // The relative ordering of original IDs and all fresh IDs is arbitrary.
  // Every decisive nontrivial row ordering compares fresh IDs with fresh IDs.
  const d=(h-1)/2+Number(mixed);
  let next=100n;
  const take=n=>seq(n).map(()=>next++);
  const z=take(h-1), [A,G]=take(2), p=take(d), x=take(h-5), y=take(2*h);
  const edges=[[s,A],[s,G],[s,p[0]],[A,a]];
  for (const t of x) edges.push([s,t]);
  for (const t of y) edges.push([G,t]);
  for (const t of z) edges.push([t,a]);
  for (let i=0;i<d;i++) edges.push([p[i],p[i+1]??b]);
  for (const cycle of [x.concat(y),z])
    cycle.forEach((v,i)=>edges.push([v,cycle[(i+1)%cycle.length]]));
  insist(next-100n===BigInt(4*h-4+d),'fresh count');
  insist(edges.length===8*h-8+d,'arc count');
  return {edges:transpose?edges.map(flip):edges,A,p1:p[0]};
}

function verifyConflict(p,q,h,save={}) {
  const tuple=conflict(p,q);
  insist(tuple,'missing conflict');
  const [s,a,b,transpose]=tuple;
  const orient=transpose?flip:d=>d;
  const roles=new Set(p.flat());
  const m=p.length-2;
  const d=new Set(p.map(e=>e[0])).size+new Set(p.map(e=>e[1])).size-3;
  const extra=Math.min(m,d);
  insist(h>=5 && h%2===1 && h>extra,'insufficient h');
  let checks=0;
  for (const mixed of [false,true]) {
    const tag=[s,a,b,transpose,h,mixed].join();
    if (!save[tag]) {
      const {edges,A,p1}=guard(tuple,h,mixed);
      const graph=context(edges,p);
      for(const raw of edges.flat()) if(!roles.has(raw)) insist(graph.core.has(raw),'unprotected helper');
      save[tag]=policies.map(policy=>{
        const result=prepare(graph,policy,mixed);
        const left=result.view[Number(transpose)].get(s);
        const low=result.view[1-Number(transpose)].get(a);
        const high=result.view[1-Number(transpose)].get(b);
        insist(left.first.get(a)===h && left.first.get(p1)===3,'lead threshold');
        insist(low.first.get(A)===h && low.first.get(s)>=h,'reverse a');
        insist(left.first.get(b)>3*h && high.first.get(s)===h+2*Number(mixed),'reverse b');
        insist(high.first.get(p1)===h-2+2*Number(mixed),'first path intersection');
        return result.run;
      });
    }
    for(const run of save[tag]) {
      const bad=run(p),good=run(q);
      for(const ans of [bad,good]){
        const nuisance=ans.rounds-ans.per.get(key(orient([s,a])))-ans.per.get(key(orient([s,b])));
        insist(nuisance>=0 && nuisance<=extra,'extra pivots');
      }
      insist(bad.rounds>=2*h && good.rounds<=h+extra && bad.rounds<=2*good.rounds,
             'directed separation');
      checks++;
    }
  }
  return checks;
}

function menus() {
  const summary={orderedComparisons:0,conflicts:0,commuting:0,diagonal:0,
    commonTarget:0,checks:0};
  for(const axes of [[[0,1],[2,3]],[[0,1],[0,1]],[[0,1],[1,2]]]){
    const tickets=axes[0].flatMap(s=>axes[1].map(t=>[s,t]));
    const orders=permutations(tickets);
    const cache={};
    for(let i=0;i<orders.length;i++) for(let j=0;j<orders.length;j++) {
      if(i===j) continue;
      summary.orderedComparisons++;
      const tup=conflict(orders[i],orders[j]);
      if(!tup){summary.commuting++;continue}
      summary.conflicts++;
      summary.diagonal+=Number(tup[0]===tup[1]||tup[0]===tup[2]);
      summary.commonTarget+=Number(tup[3]);
      for(const [h,base] of [[5,0n],[17,(1n<<64n)-4n]]) {
        const rekey=order=>order.map(edge=>edge.map(v=>base+BigInt(v)));
        summary.checks+=verifyConflict(rekey(orders[i]),rekey(orders[j]),h,cache);
      }
    }
  }
  return summary;
}

function largeMenu() {
  // 23 other tickets but at most seven nuisance rounds. Even h=9
  // suffices. Original identifiers straddle all new ones.
  const h=9,m=(1n<<64n)-1n;
  const terms=[0n,1n,2n,m-1n,m];
  const all=terms.flatMap(x=>terms.map(y=>[x,y]));
  let total=0;
  for (let i of seq(all.length)) {
    const a=all[i], b=all[5*Math.floor(i/5)+((i+1)%5)];
    const rest=all.filter(t=>t!==a&&t!==b);
    total+=verifyConflict(rest.concat([a,b]),rest.concat([b,a]),h);
  }
  return {pivots:all.length,maxNuisance:7,h,checks:total};
}

function projectionTrap() {
  // Original private leaf padding, a valid raw-graph construction.
  // A third ticket prewarms s before either conflicting ticket.
  const s=100,a=200,b=300,c=400;
  const edges=[[s,a],[s,b]];
  for(let i=0;i<4;i++) edges.push([s,i],[10+i,a],[20+i,b]);
  for(let i=0;i<9;i++) edges.push([s,220+i]);
  const bad=[[s,c],[s,a],[s,b]],good=[[s,c],[s,b],[s,a]],g=context(edges,bad);
  const results={};
  for(const p of policies) for(const mixed of [false,true]) {
    const {run}=prepare(g,p,mixed);
    const cost=[run(bad).rounds,run(good).rounds];
    insist(cost.join()===(p==='plain'?'10,6':'2,2'),'projection trap');
    results[p]=cost;
  }
  return {h:5,raw:results.plain,projected:results.projected};
}

function online(n) {
  // 0 = unresolved then adversarial order, 1 = unresolved then reversed,
  // 2 = settled at midpoint. Independent gadgets commute.
  const edges=[],a=[],b=[];
  for(let i=0;i<n;i++) {
    const x=3*i,y=x+1,t=x+2;
    edges.push([x,t],[y,t],[t,x],[t,y]);
    a.push([x,t]);b.push([y,t]);
  }
  const g=context(edges,a.concat(b));
  insist(g.core.size===3*n,'core online gadgets');
  let runs=0;
  const bounds=seq(n+1).map(B=>[B,4*n-2*B,2*n+2*B]);
  for(const m of [false,true]) for(const p of policies) {
    const {run}=prepare(g,p,m);
    const low=seq(n+1).map(()=>Infinity),high=seq(n+1).map(()=>0);
    for (let code=0;code<3**n;code++) {
      const states=seq(n).map(i=>Math.floor(code/3**i)%3);
      const pending=states.filter(v=>v!==2).length;
      for(const good of [false,true]) {
        const [first,last]=good?[b,a]:[a,b];
        const midpoint=first.filter((_,i)=>states[i]===2);
        const tail=states.flatMap((state,i)=>state===2?[last[i]]:
          (state===0?[first[i],last[i]]:[last[i],first[i]]));
        const work=2*run(midpoint.concat(tail)).rounds;
        runs++;
        for(let B=pending;B<=n;B++) {
          if(good)high[B]=Math.max(high[B],work);
          else low[B]=Math.min(low[B],work);
        }
      }
    }
    for(const [i,l,u] of bounds) insist(low[i]===l&&high[i]===u,'one-pass extremum');
  }
  return {gadgets:n,runs,columns:['B','minBadWork','maxGoodWork'],bounds};
}

function commutation(){
  const pairs=seq(2).flatMap(i=>seq(2).map(j=>[i,j]));
  let checks=0;
  const orders=permutations(pairs);
  for (const mask of seq(16)) {
    const g=context(pairs.filter((_,i)=>mask>>i&1),pairs);
    for (const p of policies) for(const mixed of [false,true]) {
      const {run}=prepare(g,p,mixed);
      for(let P of orders) for(let Q of orders) {
        if(P===Q||conflict(P,Q)) continue;
        const left=run(P),right=run(Q.concat(Q));
        insist(left.rounds===right.rounds && [...left.per].every(([k,v])=>right.per.get(k)===v),
               'commutation or duplicate replay');
        checks++;
      }
    }
  }
  return checks;
}

function finiteCase() {
  // With just the two original IDs, no padding and one fixed pair of
  // conflicting orders, universal strict separation need not follow.
  const labels=seq(2);
  const pairs=labels.flatMap(i=>labels.map(j=>[i,j]));
  const orders=permutations(pairs);
  const answers=[];
  for(const mixed of [false,true]) {
    const table=seq(16).map(mask=>{
      const g=context(pairs.filter((_,i)=>mask>>i&1),pairs);
      const {run}=prepare(g,'plain',mixed);
      return orders.map(o=>run(o).rounds);
    });
    let ties=0,belowTwo=0;
    for(let i=0;i<orders.length;i++)for(let j=i+1;j<orders.length;j++) {
      if(!conflict(orders[i],orders[j])) continue;
      const all=table.map(row=>Math.max(row[i],row[j])/Math.min(row[i],row[j]));
      if(all.every(v=>v===1)) ties++;
      if(Math.max(...all)<2)belowTwo++;
    }
    answers.push({mixed,ties,belowTwo});
  }
  return answers;
}

function sameGraph() {
  // A single geometry suffices for simultaneous asymptotic separation.
  // In meeting mode the first intersection comes two events sooner.
  let count=0;
  for (const h of [7,17,63]) for (const s of [0n,1n,2n]) for (const tr of [false,true]) {
    const a=0n,b=1n;
    const orient=tr?flip:d=>d;
    const before=[[s,3n],[4n,b]];
    const p=before.concat([[s,a],[s,b]]).map(orient);
    const q=before.concat([[s,b],[s,a]]).map(orient);
    const g=context(guard([s,a,b,tr],h,false).edges,p);
    for (const policy of policies) for(const mixed of [false,true]) {
      const {run}=prepare(g,policy,mixed);
      const bad=run(p).rounds,good=run(q).rounds;
      insist(bad>=2*h-2*Number(mixed)&&good<=h+before.length,'joint separation');
      count++;
    }
  }
  return count;
}

function noRoom(){
  const pairs=seq(2).flatMap(i=>seq(2).map(j=>[i,j]));
  const p=[[0,1],[0,0],[1,0]],q=p.slice().reverse();
  insist(conflict(p,q),'no conflict in finite test');
  let count=0;
  for(let mask=0;mask<16;mask++)for(const mixed of [false,true]){
    const g=context(pairs.filter((e,i)=>mask>>i&1),p);
    const {run}=prepare(g,'plain',mixed);
    insist(run(p).rounds===run(q).rounds,'fixed-domain separation');
    count++;
  }
  return count;
}

const result={sameGraphChecks:sameGraph(),fixedCounterexample:noRoom(),projection:projectionTrap(),separation:menus(),dense:largeMenu(),
              online:online(4),commuting:commutation(),fixedDomain:finiteCase()};
console.log(JSON.stringify(result,null,2));
