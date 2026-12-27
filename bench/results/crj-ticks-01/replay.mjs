// Independent bounded schedules. Neither clock implementation imports the other.
// A fixed seed controls both occurrence exposure and the pair selection order.
function makeClock(trace = null) {
const must=(b,why)=>{if(!b)throw Error(why)};
let seed=0xf7090783;
function rnd(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return Math.floor(seed*n/2**32)}
const stats={runs:0,positions:0,intervals:0,edges:0,clipped:0,multi:0,threshold:0,ties:0,zero:0,zeroPaid:0,lateZero:0,split:0,activationBoth:0,doubles:0,delivered:0,masks:0,debits:0};
function run(n,Q,staticTwo,count,steps) {
    must(!staticTwo||n==2,"two");
    const r=Math.sqrt(n),ceil=z=>{
        must(Number.isSafeInteger(z*z)&&z>=0,"radicand");
        if(!z)return 0;
        let q=Math.ceil(z/r);
        must(z*z<=q*q*n&&(q-1)*(q-1)*n<z*z&&Number.isSafeInteger(q*q*n),"sqrt");return q
    }
    // Phase changes are controlled entirely by integer tests. Check the floating sqrt guess above.
    const W=ceil(Q*n)-Q,U=ceil(Q);
    const newpos=()=>({R:Q,C:0,P:0,M:0,inc:0,up:null,out:0,act:false,F:0,clip:false,list:[],tookParent:false});
    const sides=Array.from({length:2},(_,dir)=>Array.from({length:count},(_,id)=>({...newpos(),dir,id})));
    const history=[];
    const next=arr=>{
        const possible=arr.filter(c=>c.list.length<n||c.list.some(o=>!o.done));
        if(!possible.length)return null;
        let c=possible[rnd(possible.length)],pick=c.list.filter(o=>!o.done);
        if(c.list.length<n&&(!pick.length||!rnd(2))){
            let o={c,e:0,p:0,k:c.list.length,done:false}
            c.list.push(o);return o;
        }return pick[rnd(pick.length)]
    };
    function m(o){return o.c.clip?(o.e>Q-7?0:Q):Q-o.e}
    function due(o){
        const c=o.c;
        if(c.R)return c.R;
        let q=staticTwo?c.unpaid[o.k]:Math.max(0,ceil(c.M+m(o)+c.F)-c.C-o.p-c.F);
        if(!c.act)q=Math.min(q,W-c.P);
        must(q>=0&&Number.isInteger(q),"due");return q;
    }
    // Optional fixed-quota cap-two variant. See bounds.md.
    function install(c){
        if(!staticTwo)return;
        let sm=c.list[0].e>=Q-c.list[0].e?0:1;
        c.unpaid=[0,0];
        let small=Math.min(c.list[0].e,Q-c.list[0].e);
        c.unpaid[sm]=Math.floor(U*small/Q);
        c.unpaid[1-sm]=U-c.unpaid[sm];
    }
    // Compare the forest to an explicit chronological tape in the test only.
    function activate(c){
        let F=c.inc;
        if(c.up&&!c.up.act){
            F+=c.out;
            c.tookParent=true;
            c.up.inc-=c.out;
            must(c.up.inc>=0,"in");
        }
        let trueF=0;
        for(let x of history)if(!x.owner&&x.both&&x.ends.some(o=>o.c===c)){
            trueF+=x.dt;x.owner=c;
        }
        must(F===trueF&&F<=Q,"owners");
        c.act=true;c.F=F;
        if(staticTwo){
            let reduction=U-(ceil(Q+F)-F);
            for(let i of [0,1]){
                let cut=Math.min(reduction,c.unpaid[i]);
                c.unpaid[i]-=cut;reduction-=cut;
            }
            must(!reduction,"discount");
        }
        stats.threshold++;
    }
    while(steps-- > 0){
        let pair=sides.map(next);
        if(pair.some(o=>!o))break;
        let stop=false;
        while(!stop){
            const dt=Math.min(...pair.map(due));
            let before=pair.map(o=>o.c.R>0),both=before.every(Boolean)
            if(dt>0){
                history.push({dt,ends:pair,both,before,owner:null});stats.intervals++;
                for(let o of pair){
                    let c=o.c;
                    if(c.R>0){
                        c.R-=dt;o.e+=dt;
                        if(o.e>Q-7)c.clip=true;
                        if(!c.R)install(c);
                    }else{
                        c.P+=dt;o.p+=dt;
                        if(staticTwo)c.unpaid[o.k]-=dt;
                    }
                }
                if(both){
                    let idx=pair[0].c.R?1:0;
                    let a=pair[idx].c,b=pair[1-idx].c;
                    must(!a.up&&!a.R&&!a.act&&!b.act,"drain");
                    a.up=b;a.out=dt;b.inc+=dt;
                    history.at(-1).child=a;
                    stats.edges++;
                    if(b.inc>dt)stats.multi++;
                }
                let ac=0;
                for(let o of pair)if(!o.c.act&&o.c.P==W){activate(o.c);ac++;}
                if(ac===2)stats.activationBoth++;
            }else stats.zero++;
            let deliveries=0;
            for(let o of pair)if(due(o)===0){
                let c=o.c;
                must(!c.R&&!o.done,"deliver");
                c.C+=o.p;c.M+=m(o);o.done=true;
                if(!o.p&&!o.e){stats.zeroPaid++;if(o.k>=3)stats.lateZero++;}
                deliveries++;
                stop=true;
            }
            if(deliveries===2)stats.ties++;
            stats.delivered+=deliveries;
            must(dt>0||stop,"progress");
            if(trace){
                const row=[n,Q,dt];
                for(const o of pair){
                    const c=o.c;
                    row.push(c.id,o.k,c.R,o.e,o.p,c.C,c.P,c.M,c.inc,c.out,+c.act,c.F,+o.done,+c.tookParent);
                }
                trace.update(row.join(",")+"\n");
            }
            for(let o of pair){
                const c=o.c;
                must(c.R>=0&&c.list.reduce((s,t)=>s+t.e,0)==Q-c.R,"reserves");
                must(c.P<=ceil((n-1)*Q+c.F)-c.F,"U budget");
                must(c.C<=c.P,"C");
                if(!staticTwo){
                    must(c.C+c.F>=ceil(c.M+c.F),"cumulative charge");
                    for(let j of c.list)
                        must(j.done||j.p*j.p*n<=m(j)*m(j),"parked overpaid");
                }
                for(let j of c.list){
                    let m0=Q-j.e,extra=2*j.p-m0;
                    must(extra<=0||extra*extra*n<=m0*m0,"individual cap");
                }
            }
        }
    }
    for(let c of sides.flat()){
        if(!c.list.length)continue;
        stats.positions++;
        let k=c.list.filter(o=>o.done).length;
        if(c.clip&&c.list.some(o=>o.e>Q-7&&o.e<Q))stats.clipped++;
        if(c.list.filter(o=>o.e>0).length>1)stats.split++;
        must(c.P+c.F<=ceil((n-1)*Q+c.F),"end U");
        must(!k||c.P+c.F>=ceil((k-1)*Q+c.F),"end E");
        if(k>=2)stats.doubles++;
        for(let o of c.list)o.v=[0,0,0,0,0,0,0,0,0];
    }
    // v holds duration, then own and opposing E and U rate components.
    // E components multiply (1,r). U components multiply (1/r,1).
    for(let x of history){
        if(x.both){
            const a=x.child,claim=a.tookParent?a:a.up.act?a.up:null;
            must(claim===x.owner,"actual edge owner");
        }
        for(let i of [0,1]){
            let o=x.ends[i],e=x.ends[1-i],v=o.v,q=x.dt;
            v[0]+=q;
            v[1+Number(!x.before[i]||x.owner===o.c)]+=q;
            v[3+Number(!x.before[1-i]||x.owner===e.c)]+=q;
            v[5+Number(x.before[i]&&!o.c.act)]+=q;
            v[7+Number(x.before[1-i]&&!e.c.act)]+=q;
        }
    }
    // Exact sign of a + b sqrt(n), including square n.
    function nn(a,b){
        must(Number.isSafeInteger(a)&&Number.isSafeInteger(b),"integer radical");
        if(a>=0&&b>=0)return true;
        if(a<0&&b<=0||a<=0&&b<0)return false;
        must(Number.isSafeInteger(a*a)&&Number.isSafeInteger(b*b*n),"mask range");
        return a>=0 ? a*a>=b*b*n : a*a<=b*b*n;
    }
    for(let c of sides.flat()){
        if(!c.list.length)continue;
        let k=c.list.filter(o=>o.done).length;
        for(let mask=0;mask<2**c.list.length;mask++){
            let Z=0,E=0,Er=0,U1=0,Ur=0,b=0;
            for(let o of c.list){
                let v=o.v;
                if(mask>>o.k&1){b++;Z-=v[0];E-=v[3];Er-=v[4];U1-=v[7];Ur-=v[8]}
                else{Z+=v[0];E+=v[1];Er+=v[2];U1+=v[5];Ur+=v[6]}
            }
            stats.masks++;
            must(nn(E+(b-k)*Q,Er+b*Q),"E dual");
            must(nn(U1+(b?Q*n:0),Ur+(b?Q+1:0)-(k?Q:0)),"U dual");
            for(let j=2;j<n;j++){
                let h=Math.min(b,j),m=Math.min(k,j),u=(h-m)*Q+h;
                must((j-1)**2<=n?nn(u*(j-1)+Q*h*n,Q*h*(j-1)+u+j*Z):nn(u+E,Q*h+Er),"truncated dual");
                stats.debits++;
            }
        }
    }
    stats.runs++;
}
return {run,stats}
}
const clock=makeClock();

function prefixes(){
    const {run,stats}=clock;
    for(let n=2;n<=10;n++){
        for(let j=0;j<164;j++){
            const rounds=1+(j*157%(n*8)),q=64+(j*251%451);
            run(n,q,false,5,rounds);
            if(n===2)run(2,q,true,6,rounds);
        }
    }
    const frozen={"runs":1640,"positions":14749,"intervals":38967,"edges":6461,"clipped":42,"multi":59,"threshold":6748,"ties":11497,"zero":2843,"zeroPaid":1966,"lateZero":1964,"split":3160,"activationBoth":579,"doubles":10435,"delivered":48644,"masks":1242170,"debits":8509982};
    if(JSON.stringify(stats)!==JSON.stringify(frozen))throw Error("schedule drift");
    return stats;
}

function saturated(){
    const {run,stats}=makeClock();
    for(let n=2;n<=8;n++){
        for(let j=0;j<80;j++){
            const q=64+j%7;
            run(n,q,false,5,12*n+1);
            if(n===2)run(2,q,true,6,12*n+1);
        }
    }
    const frozen={"runs":640,"positions":6560,"intervals":25003,"edges":2982,"clipped":81,"multi":34,
        "threshold":6182,"ties":5443,"zero":1750,"zeroPaid":1034,"lateZero":1031,"split":1762,
        "activationBoth":485,"doubles":6243,"delivered":27842,"masks":395222,"debits":1973518};
    if(JSON.stringify(stats)!==JSON.stringify(frozen))throw Error("saturation drift");
    return stats;
}

function precision(){
    const w=Math.sqrt(2)-1,d=1-Math.sqrt(2)/2;
    let f=1,tie=0,reversed=0;
    for(let j=1;j<=64;j++){
        f=d*(1+f);
        if(!tie&&f===w)tie=j;
        if(!reversed&&f<w)reversed=j;
    }
    if(tie!==29||reversed!==30)throw Error("binary64 assumption");
    const denominators=[];
    for(const r of [2n,3n,4n,9n,10n,17n]){
        let a=r-1n,b=r;
        for(let j=1;j<=256;j++){
            let x=a,y=b;
            while(y)[x,y]=[y,x%y];
            if(x!==1n||a<=0n||a>=b||b!==r**BigInt(j))throw Error("square chain");
            [a,b]=[(r-1n)*b+(r-1n)*a%b,r*b];
        }
        denominators.push({r:Number(r),bitsAt256:(b/r).toString(2).length});
    }
    return {tie,reversed,denominators};
}

function isqrt(n) {
    let x=n,y=(x+1n)>>1n;
    while(y<x){x=y;y=(x+n/x)>>1n}
    return x;
}

function ceilings(){
    const mask=(1n<<128n)-1n,cap=(1n<<32n)-1n;
    let checks=0,extra=0,exact=0,seed=171n;
    function rnd(){
        seed=(seed*6364136223846793005n+1442695040888963407n)&((1n<<64n)-1n);
        return seed;
    }
    const copies=[2n,3n,4n,9n,16n,255n,256n,65535n,65536n,65537n,65535n**2n,cap-1n,cap,
                  ...Array.from({length:500},()=>2n+rnd()%(cap-1n))];
    for(let n of copies){
        const C=1n+isqrt(mask/n);
        if(!(C*C*n>=mask+1n&&(C-1n)*(C-1n)*n<=mask))throw Error("scale");
        for(let z of [0n,1n,n-1n,n,n+1n,cap,cap*n-2n,cap*n-1n,cap*n,
                      ...Array.from({length:25},()=>rnd()%(cap*n))]){
            const a=(z*C)>>64n,probe=n*a*a,y=a+BigInt(probe<z*z);
            if(!(probe<=mask&&z*C<=mask&&y*y*n>=z*z&&(!z||(y-1n)*(y-1n)*n<z*z)))
                throw Error("ceiling witness");
            checks++;
            extra+=Number(y!==a);
            exact+=Number(y*y*n===z*z);
        }
    }
    if(checks!==17442||extra!==15259||exact!==557)throw Error("integer test drift");
    return {checks,extra,exact};
}

// Independent trace against clock.py. Only synthetic integer fields enter the digest.
function crosscheck(trace){
    const {run,stats}=makeClock(trace);
    for(let n=2;n<=8;n++){
        for(let j=0;j<32;j++)run(n,64+j*17,false,4,1+j*137%(n*7));
    }
    return {runs:stats.runs,events:stats.intervals+stats.zero,sha256:trace.digest("hex")};
}
const result={prefixes:prefixes(),saturated:saturated(),ceilings:ceilings(),precision:precision()};
if(typeof process!=="undefined"){
    const {createHash}=await import("node:crypto");
    result.trace=crosscheck(createHash("sha256"));
    if(result.trace.sha256!=="735bf77002d56a60b79437febcf230680c829c17208b368f4c000672fa4a9905")
        throw Error("cross-language drift");
}
console.log(JSON.stringify(result));
