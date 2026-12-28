"use strict";
// Synthetic positive reachability p+ in a directed simple graph.
// Each event label is a returned directed edge or END(row). No metadata.
function ok(c,s){if(!c)throw Error(s);}
function graph(n,arcs){
  const F=Array.from({length:n},()=>[]),R=F.map(()=>[]);
  for(const [a,b] of arcs){F[a].push(b);R[b].push(a);}
  for(const row of F.concat(R)){row.sort((a,b)=>a-b);ok(new Set(row).size===row.length,"duplicate edge");}
  return {n,arcs,F,R};
}
function tape(g,s,reverse){
  const {n}=g,A=reverse?g.R:g.F;
  const rows=[s],seen=new Set(rows),events=[],first=Array(n).fill(0),parent=first.slice();
  for(let i=0;i<rows.length;i++){
    const a=rows[i];
    for(const b of A[a]){
      events.push(reverse?b*n+a:a*n+b);
      if(!first[b]){first[b]=events.length;parent[b]=a;}
      if(!seen.has(b)){seen.add(b);rows.push(b);}
    }
    events.push(n*n+a);
  }
  return {s,reverse,events,first,parent,rows};
}
function tapes(g){
  const both=reverse=>g.F.map((_,s)=>tape(g,s,reverse));
  return [both(false),both(true)];
}
function prune(g,S,T,strip=false){
  const U=new Set(S),V=new Set(T),K=new Set();
  for(let x=0;x<g.n;x++)if(g.F[x].some(y=>y!==x) && g.R[x].some(y=>y!==x))K.add(x);
  const arcs=g.arcs.filter(([a,b])=>a===b&&strip ? U.has(a)&&V.has(a)
    :(U.has(a)||K.has(a))&&(V.has(b)||K.has(b)));
  return {g:graph(g.n,arcs),A:new Set([...U,...K]),B:new Set([...V,...K])};
}
function product(S,T){return S.flatMap(s=>T.map(t=>[s,t]));}
function proof(ts,s,t,mixed){
  const f=ts[0][s],r=ts[1][t];
  const yes=Boolean(f.first[t]);
  ok(yes===Boolean(r.first[s]),"directions disagree");
  const pairs=[[yes?f.first[t]:f.events.length,0,-1],[0,yes?r.first[s]:r.events.length,-2]];
  if(mixed)for(let v=0;v<f.first.length;v++){
    if(v!==s && v!==t && f.first[v] && r.first[v]){
      ok(yes,"negative meet");
      pairs.push([f.first[v],r.first[v],v]);
    }
  }
  return {yes,pairs};
}
function easy(pairs,x,y){return pairs.some(([a,b])=>a<=x&&b<=y);}
function paired(ts,D,mixed,keep=false){
  const n=ts[0].length,X=Array(n).fill(0),Y=X.slice();
  const counts=[];
  let total=0;
  for(const [s,t] of D){
    const q=proof(ts,s,t,mixed);
    let d=Infinity;
    for(const [x,y] of q.pairs)d=Math.min(d,Math.max(0,x-X[s],y-Y[t]));
    X[s]+=d;Y[t]+=d;
    if(keep)counts.push(d);
    total+=d*2;
  }
  return keep?{total,counts,X,Y}:total;
}
// Exact tiny comparator: branch only on unmet monotone clauses.
function optimum(ts,D,mixed){
  const n=ts[0].length,Z=Array(2*n).fill(0);
  const q=D.map(([s,t])=>[s,n+t,proof(ts,s,t,mixed).pairs]);
  let best=Infinity;
  function go(i,sum){
    if(sum>=best)return;
    while(i<q.length && easy(q[i][2],Z[q[i][0]],Z[q[i][1]]))i++;
    if(i===q.length){best=sum;return;}
    const [s,t,pairs]=q[i],a=Z[s],b=Z[t];
    for(const [x,y] of pairs){
      Z[s]=Math.max(a,x);Z[t]=Math.max(b,y);
      go(i+1,sum+Z[s]-a+Z[t]-b);
    }
    Z[s]=a;Z[t]=b;
  }
  go(0,0);return best;
}

function couple(S,D,old,nw,mixed,counters){
 const n=old[0].length;
 const X=[Array(n).fill(0),Array(n).fill(0)],Y=[Array(n).fill(0),Array(n).fill(0)];
 let work=0,nextWork=0,Phi=0;
 function need(ts,s,t,depth){
    let delta=Infinity;
    for(const [i,j] of proof(ts,s,t,mixed).pairs){
       delta=Math.min(delta,Math.max(0,i-depth[0][s],j-depth[1][t]));
    }
    return delta;
 }
 for(const [s,t] of D){
    const v=[s,t], d=need(old,s,t,X),e=need(nw,s,t,Y);
    let change=0;
    for(let b=0;b<2;b++){
       const k=v[b],rank=nw.rank[b][k];
       const before=rank[X[b][k]]-Y[b][k];
       X[b][k]+=d;Y[b][k]+=e;
       const after=rank[X[b][k]]-Y[b][k];
       change+=Math.max(0,after)-Math.max(0,before);
       ok(after-before<=d-e,"contraction");
    }
    counters.transitions++;counters.rebounds+=Number(e>d);
    Phi+=change;work+=d;nextWork+=e;
    ok(change<=d-e && Phi>=0 && Phi+nextWork<=work,"potential");
 }
 return [work*2,nextWork*2];
}

function sub(old,now){
  let i=0;
  for(const x of old)if(x===now[i])i++;
  return i===now.length;
}
function allTapes(g,S,T,old,z){
  const reduced=tapes(z.g);
  const n=g.n,labels=new Set(z.g.arcs.map(([a,b])=>a*n+b));
  const m=[[],[]];
  for(let i=0;i<2;i++)for(const r of (i?T:S)){
    const x=old[i][r],y=reduced[i][r],pass=i?z.A:z.B,rank=[0];
    let j=0;
    for(const a of x.events){
      if(a<n*n ? labels.has(a) : a-n*n===r||pass.has(a-n*n)){
        ok(y.events[j]===a,"event mismatch");j++;
      }
      rank.push(j);
    }
    ok(j===y.events.length,"incomplete projection");m[i][r]=rank;
    for(const v of pass)if(x.first[v] && v!==r)
      ok(y.first[v]===rank[x.first[v]],"survivor first hit");
  }
  for(const [s,t] of product(S,T)){
    const a=proof(old,s,t,true),b=proof(reduced,s,t,true);
    ok(a.yes===b.yes,"truth changed");
    for(const [x,y,w] of a.pairs){
      const xx=m[0][s][x],yy=m[1][t][y];
      ok(b.pairs.some(([u,v,k])=>k===w && u===xx && v===yy),"corner changed");
    }
  }
  reduced.rank=m;
  return reduced;
}
function instance(mask,n){
  const edges=[];
  for(let a=0;a<n;a++)for(let b=0;b<n;b++)if(mask&(1<<(a*n+b)))edges.push([a,b]);
  return graph(n,edges);
}
function exhaustive(){
 const n=3,subsets=[];
 for(let i=1;i<2**n;i++)subsets.push([0,1,2].filter(v=>i>>v&1));
 const result={transitions:0,rebounds:0,graphs:0,sets:0,corners:0,direct:0,mixed:0,strict:0,increases:0};
 const negatives={};
 for(let m=0;m<2**(n*n);m++){
   const g=instance(m,n),old=tapes(g);result.graphs++;
   for(const S of subsets)for(const T of subsets){
     result.sets++;
     const D=product(S,T);
     const z=prune(g,S,T),nw=allTapes(g,S,T,old,z);
     const chopped=allTapes(g,S,T,old,prune(g,S,T,true));
     allTapes(prune(g,S,T,true).g,S,T,chopped,completeCone(prune(g,S,T,true).g,S,T));
     for(const [s,t] of D)result.corners+=proof(old,s,t,true).pairs.length;

     for(const mixed of [false,true]){
       const k=mixed?"mixed":"direct";
       const [c,d]=couple(S,D,old,nw,mixed,result);
       if (D.length>4)continue;
       result[k]++;
       const a=optimum(old,D,mixed),b=optimum(nw,D,mixed);
       ok(b<=a && d<=2*b && c<=2*a,"price failure");
       if(b<a)result.strict++;
       if(d>c){
         result.increases++;
         if(!negatives[k])negatives[k]={arcs:g.arcs,S,T,a,b,c,d};
       }
     }
   }
 }
 return {result,negatives};
}

function completeCone(g,S,T){
 const ts=tapes(g);
 const F=new Set(S.flatMap(s=>ts[0][s].rows));
 const R=new Set(T.flatMap(t=>ts[1][t].rows));
 const M=new Set([...F].filter(v=>R.has(v)));
 return {g:graph(g.n,g.arcs.filter(([a,b])=>F.has(a)&&R.has(b))),A:M,B:M};
}
function sample(){
 const G=graph(2,[[0,0],[0,1],[1,1]]);
 const C=prune(G,[0],[1]);
 const O=tapes(G),N=allTapes(G,[0],[1],O,C);
 const t=ts=>ts[0][0].events.map(a=>a<4?[Math.floor(a/2),a%2]:"END("+String(a-4)+")");
 ok(O[0][0].first[0]>0 && N[0][0].first[0]===0,"erased self-return");
 const G2=graph(4,[[0,0]]),S=[0,1],T=[2,3],D=product(S,T);
 const prev=tapes(G2),nw=allTapes(G2,S,T,prev,prune(G2,S,T));
 const seq={before:paired(prev,D,false,true).counts,after:paired(nw,D,false,true).counts};
 const g=graph(3,[[0,1],[0,2]]),o=tapes(g);
 const order={lateFirst:paired(o,[[0,2],[0,1]],false),earlyFirst:paired(o,[[0,1],[0,2]],false)};
 ok(order.lateFirst===2&&order.earlyFirst===4,"order");
 const m=12;
 const star=graph(m+2,Array.from({length:m},(_,i)=>[[0,i+1],[i+1,m+1]]).flat());
 const p=tapes(prune(star,[0],[m+1]).g),pair=[[0,m+1]];
 const comparators={direct:optimum(p,pair,false),mixed:optimum(p,pair,true),
    pairedDirect:paired(p,pair,false),pairedMixed:paired(p,pair,true)};
 ok(comparators.direct===m+2&&comparators.mixed===2,"mixed distinction");
 return {withLoops:t(O),filtered:t(N),seq,order,comparators};
}

function corridor(g,ts,D){
  function reachable(t,v){return t.s===v||Boolean(t.first[v]);}
  return graph(g.n,g.arcs.filter(([a,b])=>D.some(([s,t])=>reachable(ts[0][s],a)&&reachable(ts[1][t],b))));
}
function sparse(){
  const D=[[0,7],[0,9],[1,7],[2,6]];
  const A=[[0,3],[0,4],[0,5],[2,5],[3,6],[4,7],[5,3],[5,8],[8,9]];
  for(let i=10;i<14;i++)A.push([1,i],[i,7]);
  A.push([9,14],[14,9]);
  const g=graph(15,A),old=tapes(g),h=corridor(g,old,D),next=tapes(h);
  const desc=ts=>({rows:ts[0][0].rows,paired:paired(ts,D,false,true).counts,opt:optimum(ts,D,false),mixed:optimum(ts,D,true)});
  ok(paired(old,D,false)<paired(next,D,false),"projection with reordered rows");
  ok(optimum(next,D,false)<=optimum(old,D,false) && optimum(next,D,true)<=optimum(old,D,true),"sparse optimum");
  return {arcs:A,D,before:desc(old),after:desc(next),removed:A.filter(x=>!h.arcs.includes(x)),subsequence:sub(old[0][0].events,next[0][0].events)};
}


function boundaries(){
 // Same heuristic, different order after one source-only edge is removed.
 const g=graph(4,[[0,1],[0,2],[3,1]]),S=[0],T=[1,2];
 const z=prune(g,S,T),old=tapes(g),nw=allTapes(g,S,T,old,z);
 const arrange=h=>product(S,T).sort((a,b)=>h.R[a[1]].length-h.R[b[1]].length || a[1]-b[1]);
 const before=arrange(g),after=arrange(z.g);
 const order={before,after,original:paired(old,before,false),same:paired(nw,before,false),
              recomputed:paired(nw,after,false)};
 ok(order.original===2&&order.same===2&&order.recomputed===4,"adaptive order");
 // A previously unused root can start work. Its inherited price may be high.
 const h=graph(4,[[0,0]]),t=[2,3],s=[0,1],D=product(s,t);
 const H=tapes(h),N=allTapes(h,s,t,H,prune(h,s,t));
 function costs(ts){
   const p=paired(ts,D,false,true);
   const bill=(d,i)=>ts[i].reduce((acc,row,r)=>acc+row.events.slice(0,d[r]).reduce(
      (a,k)=>a+(k===h.n*h.n+1?100:1),0),0);
   return {events:p.total,weighted:bill(p.X,0)+bill(p.Y,1),F:p.X,R:p.Y};
 }
 const price={original:costs(H),projected:costs(N)};
 ok(price.original.weighted===4&&price.projected.weighted===103,"weighted caveat");
 const loop=graph(2,[[0,0]]),cycle=graph(2,[[0,1],[1,0]]),empty=graph(2,[]);
 const diagonal=[loop,cycle,empty].map(a=>{
   const z=prune(a,[0],[0],true),newer=allTapes(a,[0],[0],tapes(a),z);
   return {yes:proof(newer,0,0,true).yes,first:newer[0][0].first[0],
           direct:optimum(newer,[[0,0]],false),mixed:optimum(newer,[[0,0]],true)};
 });
 ok(diagonal[0].first===1 && diagonal[1].first===3 && !diagonal[2].yes,"positive closure");
 return {order,price,diagonal};
}
function factors(){
 let seed=181101;
 const random=n=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return Math.floor(n*seed/4294967296);};
 const stats={graphs:0,rectangles:0,occurrences:0,repetitions:0,transitions:0,rebounds:0};
 for(let pass=0;pass<1024;pass++){
   const n=4+random(5),chance=1+random(6),arcs=[],D=[];
   for(let u=0;u<n;u++)for(let v=0;v<n;v++)if(random(10)<chance)arcs.push([u,v]);
   const terms=()=>Array.from({length:1+random(3)},()=>random(n));
   const pieces=1+random(3);
   for(let i=0;i<pieces;i++)D.push(...product(terms(),terms()));
   const g=graph(n,arcs),S=[...new Set(D.map(([s])=>s))],T=[...new Set(D.map(([,t])=>t))];
   const old=tapes(g),nw=allTapes(g,S,T,old,prune(g,S,T));
   const unique=[...new Map(D.map(p=>[p.join("/"),p])).values()];
   for(const mixed of [false,true]){
      const [a,b]=couple(S,D,old,nw,mixed,stats);
      ok(a===paired(old,unique,mixed)&&b===paired(nw,unique,mixed),"stable deduplication");
   }
   stats.graphs++;stats.rectangles+=pieces;stats.occurrences+=D.length;
   stats.repetitions+=D.length-unique.length;
 }
 return stats;
}
console.log(JSON.stringify({controls:sample(),sparse:sparse(),full:exhaustive(),
  boundaries:boundaries(),factorized:factors()},null,2));
