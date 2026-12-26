"""Predict the three common-goal wire records with complete keys and absolute prices."""
from dataclasses import dataclass,field
from .projection import Plan,Price,check,compile_plan,cuts
from .workloads import MAX,RATES


@dataclass(frozen=True)
class Receipt:
    trace: dict
    meter: dict
    answer: dict
    cost: Price
    optima: Price


@dataclass
class _Replay:
    plan: Plan
    arm: str = "composite"
    issued: int = 0
    omitted: int = 0
    delivered: set = field(default_factory=set)
    attempts: int = 0
    paid: int = 0
    reverse: int = 0
    early: int = 0
    waived: int = 0
    quotes: int = 0
    synthetic: int = 0
    plus_after_skip: int = 0
    redundant: int = 0
    composed: int = 0
    certificates: int = 0
    arrivals: set = field(default_factory=set)
    seen: set = field(default_factory=set)
    pivots: set = field(default_factory=set)
    openings: set = field(default_factory=set)
    extensions: set = field(default_factory=set)
    owners: dict = field(default_factory=dict)
    skips: list = field(default_factory=list)
    events: list = field(default_factory=list)
    decisions: list = field(default_factory=list)
    zeros: list = field(default_factory=list)

    def pair(self,x):
        y=self.plan.request.graph.goal
        return [y,x] if self.plan.request.reverse else [x,y]

    def event(self, x, opposite, cell, index, exhausted):
        rev=opposite!=self.plan.request.reverse
        pair=self.pair(x)
        self.events.append([self.attempts,*pair,"r" if rev else "f",pair[rev],
                            index,cell.child,exhausted])
        self.synthetic+=int(cell.previous==MAX)

    def advance(self,x):
        cell=self.plan.right[self.reverse]
        self.reverse+=1
        self.event(x,True,cell,self.reverse,self.reverse==len(self.plan.right))
        if cell.child is not None:
            self.arrivals.add(cell.child)

    def verdict(self,x,local,done):
        job=self.plan.request
        forward=job.graph.goal in local
        reverse=x in self.arrivals
        if job.reverse:
            forward,reverse=reverse,forward
        if forward:
            return "forward",True
        if reverse:
            return "reverse",True
        if done or self.reverse==len(self.plan.right):
            return "exhaust",False
        if job.meeting and not local.isdisjoint(self.arrivals):
            return "meet",True
        return None

    def classify(self,x,cell,fresh):
        self.openings.add((x,cell.head))
        if fresh:
            self.extensions.add((x,cell.head))
        self.seen.add(cell.key)

    def pivot(self,x):
        job=self.plan.request
        p,q=RATES[job.rate]
        local=set()
        if (result:=self.verdict(x,local,False)) is not None:
            return result
        skipped=False
        ordinal=0
        cells=self.plan.left[x]
        for i,cell in enumerate(cells,1):
            last=i==len(cells)
            if cell.owner:
                check(self.owners.get(cell.head)==cell.owner,"skip owner")
                self.skips.append([self.attempts,*self.pair(x),cell.head,cell.owner,int(not last)])
                skipped=True
                if last:
                    break
                continue
            self.attempts+=1
            fresh=cell.key not in self.seen
            # Use absolute prefix prices and explicit key sets. The engine
            # instead uses a signed residue, posting boundaries and ordinals.
            current=p*(self.paid+self.issued+self.omitted)+q*len(self.seen)
            following=current+p+q*int(fresh)
            crossing=(p+q)*(self.reverse+1)
            both=self.arm!="composite" and current+p==crossing
            new=self.arm=="opposite" and fresh and following==crossing
            if cell.previous==0 and not both and current+p<=crossing<current+p+q:
                self.quotes+=1
            early=both or new or following>crossing
            if early:
                self.early+=1
                self.advance(x)
                if (result:=self.verdict(x,local,False)) is not None:
                    self.waived+=1
                    if both:
                        self.quotes+=int(cell.previous==0)
                        self.omitted+=int(not fresh)
                    if new:
                        self.classify(x,cell,True)
                        self.issued+=1
                    self.plus_after_skip+=int(skipped and result[1])
                    return result
            self.pivots.add(x)
            self.paid+=1
            ordinal+=1
            self.classify(x,cell,fresh)
            self.delivered.add(cell.key)
            self.event(x,False,cell,ordinal,last and cell.child is None)
            if cell.child is not None:
                local.add(cell.child)
            if not early and following==crossing:
                self.advance(x)
            result=self.verdict(x,local,last and cell.child is None)
            if result is not None:
                if result[1] or not last:
                    self.plus_after_skip+=int(skipped and result[1])
                    return result
                break
        check(not self.plan.truth[x],"incomplete positive")
        if x!=job.graph.goal:
            before=len(self.owners)
            for y in local|{x}:
                self.owners.setdefault(y,x)
            if len(self.owners)==before:
                self.redundant+=1
            else:
                self.certificates+=1
                self.composed+=int(skipped)
        return ("seal" if skipped else "exhaust"),False

    def simulate(self):
        nontrivial=[]
        for x in self.plan.order:
            if x in self.plan.zeros:
                answer=self.plan.zeros[x]
                self.zeros.append([*self.pair(x),answer])
                self.decisions.append([0,*self.pair(x),"zero",answer])
            else:
                proof,answer=self.pivot(x)
                nontrivial.append([self.attempts,*self.pair(x),proof,answer])
            check(answer==self.plan.truth[x],"wrong polarity")
        self.decisions.extend(nontrivial)
        return self.receipt()

    def receipt(self):
        job=self.plan.request
        p,q=RATES[job.rate]
        h,f,u,r=len(self.pivots),self.paid,len(self.delivered),self.reverse
        pending=len(self.seen-self.delivered)
        shadow_f=f+self.omitted+self.issued
        shadow_u=len(self.seen)
        check(0<=pending<=self.issued and shadow_u==u+pending,"unpaid postings")
        cost=Price(u+r,f+r,q*(u+r)+p*(f+r))
        prices=list(cuts(self.plan))
        opt=Price(*(min(column) for column in zip(*prices)))
        check(opt.weighted<=cost.weighted and
              max(p*shadow_f+q*shadow_u,(p+q)*r)<=opt.weighted,"single plan")
        check(h<=u<=f and shadow_u<=r<=f+self.issued and self.attempts==f+self.waived,"complete counts")
        check(self.waived<=self.early<=r and len(self.events)==r+f,"event totals")
        strategy=job.strategy.replace("union-composite-",f"union-{self.arm}-")
        fields=dict(strategy=strategy,plus=not job.graph.star,inverse=job.inverse,
                    predicate_known=job.graph.known,composite_h=h)
        trace=dict(v=76,**fields,pairs=[self.pair(x) for x in self.plan.order],zero=self.zeros,
                   events=self.events,skips=self.skips,decisions=self.decisions)
        accepted=[[*pair,i] for i,(x,pair) in enumerate(zip(job.graph.roots,job.pairs),1)
                  if self.plan.truth[x]]
        answer=dict(case=job.key.replace(job.strategy,strategy),ok=True,rows=accepted)
        edges=sum(e[6] is not None for e in self.events)
        meter=dict(v=1,**fields,eligible=True,reason="eligible",fallback=False,trace_omitted=False,
                   rows=len(job.pairs),sources=len({x for x,_ in job.pairs}),
                   targets=len({y for _,y in job.pairs}),pairs=len(self.plan.order),
                   events=f+r,edges=edges,rounds=self.attempts,seeks=f+r-self.synthetic,
                   counts=self.plan.predicates,pruned_edges=0,gap_hits=0,walk_hits=0,
                   list_ends=f+r-edges,certificate_roots=self.certificates,
                   skipped_vertices=len(self.skips),pending_skips=sum(s[-1] for s in self.skips),
                   sealed=sum(d[3]=="seal" for d in self.decisions),
                   positive_after_skip=self.plus_after_skip,redundant_roots=self.redundant,
                   composed_roots=self.composed,union_vertices=len(self.owners),
                   watermark_entries=len({v for v,_ in self.seen}),
                   watermark_hits=f+self.issued-shadow_u,watermark_misses=shadow_u,posting_visits=len(self.openings),
                   posting_commits=len(self.openings),posting_extensions=len(self.extensions),
                   composite_p=p,composite_q=q,composite_f=f,composite_u=u,composite_r=r,
                   composite_early=self.early,composite_waived=self.waived,
                   composite_quotes=self.quotes)
        if self.arm!="composite":
            trace.update(v=83,omitted=self.omitted)
            meter.update(composite_omitted=self.omitted)
        if self.arm=="opposite":
            trace.update(v=85,issued=self.issued,pending=pending)
            meter.update(composite_issued=self.issued,composite_pending=pending)
        return Receipt(trace,meter,answer,cost,opt)


def expected(job,arm="composite"):
    check(arm in ("composite","rebate","opposite"),"unknown scheduling policy")
    return _Replay(compile_plan(job),arm).simulate()
