'use strict';
// Independent bit-mask check. One label, globally ordered distinct triples.
// A neighbor delivery is represented by its positive bit, an end by zero.
const fail=(why,z)=>{throw new Error(why+' '+JSON.stringify(z))};
const bit=x=>1<<x, low=b=>31-Math.clz32(b&-b);
function transpose(rows) {
  const a=Array(rows.length).fill(0);
  for(let i=0;i<rows.length;i++)for(let b=rows[i];b;b&=b-1)a[low(b)]|=bit(i);
  return a;
}
function raw(r,root) {
  let done=bit(root), events=[], positives=[0], rows=[], q=[root];
  for(let u of q) {
    for(let b=r[u];b;b&=b-1) {
      const x=low(b); events.push(x); rows.push(u);
      positives.push(positives.at(-1)|bit(x));
      if(!(done&bit(x))){q.push(x);done|=bit(x)}
    }
    events.push(-1);rows.push(u);positives.push(positives.at(-1));
  }
  return {events,rows,positives};
}
// The selector uses first terminal class (opposite direction row signature),
// and all strict record minima of potential witnesses per next neighbor.
// Cover inclusion tests only decide whether to enqueue, never pay a path.
function project(r,back,root) {
  let seen=0,promised=r[root],classes=new Set(),best=Array(r.length).fill(r.length),
      list=[],positives=[0],masks=[0],witness=[0],record=0,leaders=0,
      byClass=new Map(),ord=0,probes=0;
  const queue=[root];
  for(let u of queue) {
    let localKeys=new Set(),repeat=new Set(),allHeads=new Set();
    for(let b=r[u];b;b&=b-1) {
      let x=low(b),dest=back[x],next=r[x];
      let head=!allHeads.has(dest);allHeads.add(dest);
      const rawEvent = head || (next&&!localKeys.has(next));
      localKeys.add(next);
      if(head && classes.has(dest)) repeat.add(dest);
      // A class seen on a previous row needs no members read here.
      if(repeat.has(dest)){if(!(seen&bit(x)))fail("premature class",{r,u,x});continue}
      if(seen&bit(x))fail('duplicate ID',{r,u,x});
      seen|=bit(x);
      let first=!classes.has(dest);classes.add(dest);
      let cheaper=x<(byClass.get(next)??r.length);
      if(cheaper)byClass.set(next,x);
      if(first||next&&cheaper)ord++;
      let useful=false;
      for(let c=next;c;c&=c-1){
        const y=low(c); probes++;
        if(x<best[y]){useful=true;best[y]=x}
      }
      if(useful && !cheaper)fail("class minimum",{r,u,x});
      if(next&~promised) {
        if(!useful)fail("coverage",{r,u,x});
        queue.push(x);
        promised|=next;
      }
      if(!(useful || first))continue;
      if(!rawEvent)fail('local deletion',{r,u,x});
      list.push([u,x]);positives.push(positives.at(-1)|bit(x));
      if(useful)record|=bit(x);
      if(first)leaders|=bit(x);
      witness.push(record);masks.push(leaders);
    }
    list.push([u,-1]); positives.push(positives.at(-1));
    witness.push(record);masks.push(leaders);
  }
  return {list,queue,positives,witness,masks,probes,seen,ord};
}
function audit(r,back,root,z) {
  const a=raw(r,root), b=project(r,back,root), n=r.length;
  const map=[0],lift=[0],first=new Map();
  let j=0,leaders=0,minima=0,scanned=0;
  for(let i=0;i<a.events.length;i++){
    let x=a.events[i],u=a.rows[i];
    if(x>=0) {
      let terminal=!first.has(back[x]);
      if(terminal){leaders|=bit(x);first.set(back[x],u)}
      // Necessity uses only the opposite cursor's first raw row.
      let must=false;
      for(let t=0;t<n && !must;t++) {
        let prefix=back[t]&((bit(x)<<1)-1);
        if((prefix&bit(x)) && !(a.positives[i]&prefix))must=true;
      }
      if(must)minima|=bit(x);
      if((must||terminal)!==(b.list[j]?.[0]===u&&b.list[j]?.[1]===x))
        fail('wrong neighbor',{r,root,i,j,x,must,terminal,b});
      scanned++;
    }
    if(b.list[j]?.[0]===u&&b.list[j][1]===x) {
      j++;lift.push(i+1);
      let guard=0;
      for(let y=0;y<n;y++)if(first.has(back[y])&&
        (first.get(back[y])!==u||x===-1||y<=x))guard|=bit(y);
      if(guard!==a.positives[i+1])fail('direct guard',{r,root,i,j,guard});
    }
    if(b.witness[j]!==minima || b.masks[j]!==leaders)fail("prefix",{r,root,i,j,b});
    map.push(j);
  }
  if(j!==b.list.length||b.seen!==a.positives.at(-1)||b.probes>scanned)fail('envelope',{r,root,j,a,b});
  lift[j]=a.events.length;
  for(let i=1;i<=j;i++)if(lift[i]<=lift[i-1]||map[lift[i]]!==i)fail('lift',{r,root,i});
  z.tapes++;z.raw+=a.events.length; z.selected+=j;
  z.classGain+=b.ord-b.positives.length+1+b.queue.length;
  z.necessary+=minima.toString(2).replace(/0/g,"").length;
  z.probes+=b.probes;z.charged+=scanned;
  return {a,b,map,lift,...signatures(a,r)};
}
// Test the dual membership criterion on the raw rows independently.
function signatures(a,r) {
  const n=r.length, scores=Array(n).fill(n), out=[scores.slice()];
  let done=0, ranges=[[done,-1,-1]];
  for(let i=0;i<a.events.length;i++){
    let x=a.events[i],u=a.rows[i];
    if(x<0)done|=bit(u);
    else for(let row=r[x];row;row&=row-1) {
      let id=low(row);scores[id]=Math.min(scores[id],x);
    }
    ranges.push([done,x===-1?-1:u,x]);out.push(scores.slice());
  }
  return {out,ranges};
}
function meetAt(left,right,n) {
  const [done,u,x]=left;
  if(u>=0 && right[u]<=x)return true;
  for(let b=done;b;b&=b-1)if(right[low(b)]<n)return true;
  return false;
}
function check(r,z,n=r.length) {
  let t=transpose(r),f=r.map((_,i)=>audit(r,t,i,z)),g=r.map((_,j)=>audit(t,r,j,z));
  z.graphs++;
  for(let {a,b,map,ranges:r0,out:f0} of f)for(let {a:c,b:d,map:p,ranges:r1,out:f1} of g) {
    for(let i=0;i<a.positives.length;i++)for(let j=0;j<c.positives.length;j++){
      let raw=a.positives[i]&c.positives[j];
      let hit=b.witness[map[i]]&d.witness[p[j]];
      if((raw&-raw)!==(hit&-hit))fail("least witness",{r,i,j,raw,hit});
      if(!!raw!==meetAt(r0[i],f1[j],n)||!!raw!==meetAt(r1[j],f0[i],n))
        fail('dual restart',{r,i,j});
      z.cuts++;
    }
  }
}
function exhaustive(n) {
 const z={n,graphs:0,tapes:0,raw:0,selected:0,necessary:0,classGain:0,probes:0,charged:0,cuts:0};
 for(let mask=0;mask<2**(n*n);mask++)check(Array.from({length:n},(_,i)=>(mask>>(i*n))&(bit(n)-1)),z);
 return z;
}
// Independent test over distinct prefix sets rather than traces.
// Keeping the live bottom k of each opposite row is stricter
// than keeping the union of their record events over time.
function bottom(ids,k){
  let b=ids;
  while(b && k-- > 0)b&=b-1;
  return ids^b;
}
function allSets(rows) {
  const prefixes=new Set();
  for(let root=0;root<rows.length;root++)
    for(const ids of raw(rows,root).positives)prefixes.add(ids);
  return Array.from(prefixes);
}
function liveMap(prefixes,opposite,k,other,z) {
  const sides=new Map();
  for(const a of prefixes) {
    const win=opposite.reduce((v,b)=>v | bottom(a&b,k),0);
    let forced=0;
    // If an opposite real prefix leaves <=k common IDs,
    // all of them must stay for the truncated count.
    for(const b of other)if(bottom(a&b,k)===(a&b))forced|=a&b;
    if(win!==forced)fail("necessity",{a,k,opposite,win,forced});
    sides.set(a,win);z.sides++;
  }
  return sides;
}
function checkRanks(n) {
  let z={n,sides:0,pairs:0};
  for(let bits=0;bits<2**(n*n);bits++) {
    const rows=Array.from({length:n},(_,i)=>(bits>>(i*n))&(bit(n)-1));
    const t=transpose(rows);
    const f=allSets(rows), b=allSets(t);
    for(let k=1;k<=n;k++) {
      const s=liveMap(f,t,k,b,z),w=liveMap(b,rows,k,f,z);
      for(const a of f)for(const y of b) {
        if(bottom(a&y,k)!==bottom(s.get(a)&w.get(y),k))
          fail('k-th common witness',{rows,a,y,k});
        z.pairs++;
      }
    }
  }
  return z;
}
const checks=[1,2,3,4];
const results={events:checks.map(exhaustive),live:checks.map(checkRanks)};
process.stdout.write(JSON.stringify(results, null, 2)+"\n");
