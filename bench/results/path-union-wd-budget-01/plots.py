"""Static self-contained charts. A point is a worker in one pass, never an API-pooled mean."""
from html import escape
from math import ceil, floor
from checks import ARMS, BUDGETS, LABELS

INK = "#142f43"
SLATE = "#475f70"
TEAL = "#006957"
BLUE = "#205993"
RUST = "#913f25"
LINE = "#dae5eb"
MIST = "#f4f8fa"


class Plot:
    def __init__(self, width, height, title, desc):
        self.lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="title description">',
            '<title id="title">'+escape(title)+'</title>',
            '<desc id="description">'+escape(desc)+'</desc>',
            '<rect width="100%" height="100%" fill="#fff"/>',
            '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">',
        ]

    def text(self,x,y,label,size=15,color=INK,bold=400,anchor="start"):
        self.lines.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{bold}" text-anchor="{anchor}">{escape(str(label))}</text>')

    def rect(self,x,y,w,h,color,r=0):
        self.lines.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>')

    def line(self,x,y,u,v,color=LINE,stroke=1):
        self.lines.append(f'<line x1="{x:.2f}" y1="{y}" x2="{u:.2f}" y2="{v}" stroke="{color}" stroke-width="{stroke}"/>')

    def dot(self,x,y,color):
        self.lines.append(f'<circle cx="{x:.2f}" cy="{y}" r="3" fill="{color}" fill-opacity="0.74"/>')

    def finish(self):
        return ("\n".join(self.lines+["</g>","</svg>"])+"\n").encode("utf-8")


def latency(summary,api):
    label = "Embedded Rust" if api=="ids" else "HTTP server"
    title = label + "  /  1 GiB query allowance"
    p=Plot(1200,692,title,
           "S and U reached the memory limit in every block. Each other row shows 18 correct first calls and 18 correct repeats. The dot plots have separate horizontal scales.")
    p.text(34,37,"WDBENCH    /    POSITIVE RETURN    /    18 PAIRED BLOCKS",14,TEAL,700)
    p.text(34,80,title,33,INK,700)
    detail = "Rust helper clock excludes typed export." if api=="ids" else "Loopback clock includes connection and full response drain."
    p.text(34,111,detail + "  Same process for both calls. Each panel has its own millisecond scale.",17,SLATE)
    by={(r["arm"],r["sample"]):r for r in summary["cells"] if r["api"]==api}
    p.text(36,154,"Strategy",17,INK,700)
    p.text(226,154,"Correct",15,SLATE,700,"end")
    for i,arm in enumerate(ARMS):
        y=220+46*i
        p.rect(28,y-22,1144,44,"#e4f4ee" if arm=="T" else (MIST if i%2==0 else "#ffffff"),4)
        color=TEAL if arm=="T" else INK
        p.text(40,y+6,arm,17,color,700)
        p.text(72,y+6,LABELS[arm],17,color,700 if arm=="T" else 400)
        correct=sum(by[arm,s]["correct"] for s in ("first","repeat"))
        p.text(226,y+6,f"{correct} / 36",16,color if correct else RUST,700,"end")
    for x,sample,caption,base in [(266,"first","First request",100),(742,"repeat","Repeat request",50)]:
        width=325
        right=x+418
        all_values=[v/1e6 for r in summary["cells"] if r["sample"]==sample
                    for v in r.get("native_ns",{}).get("blocks",[])]
        tick=base
        while ceil(max(all_values)/tick)-floor(min(all_values)/tick)>6:
            tick*=2
        lo=floor(min(all_values)/tick)*tick
        hi=ceil(max(all_values)/tick)*tick
        def xcoord(ms):
            return x + (ms-lo)*width/(hi-lo)
        p.text(x,154,caption + "  ·  ms",17,INK,700)
        p.text(right,154,"p50",16,SLATE,700,"end")
        for t in range(lo,hi+1,tick):
            pos=round(xcoord(t),2)
            p.text(pos,183,t,14,SLATE,400,"middle")
            p.line(pos,195,pos,610)
        for i,arm in enumerate(ARMS):
            y=220+46*i
            dist=by[arm,sample].get("native_ns")
            if not dist:
                p.rect(x+43,y-15,239,30,"#ffefe6",6)
                p.text(x+162,y+5,"18 memory refusals",15,RUST,700,"middle")
                p.text(right,y+6,"—",17,RUST,700,"end")
                continue
            color=TEAL if arm=="T" else BLUE
            low,mid,high=(xcoord(dist[k]/1e6) for k in ("minimum","p50","maximum"))
            p.line(low,y,high,y,"#96abb9",2)
            for j,n in enumerate(dist["blocks"]):
                p.dot(xcoord(n/1e6),y+((j*7)%5-2)*4,color)
            p.line(mid,y-13,mid,y+13,INK,3)
            p.text(right,y+6,f'{dist["p50"]/1e6:.1f}',17,color,700,"end")
    p.line(32,622,1168,622)
    p.text(34,650,"Each dot represents one correct answer. The vertical mark shows p50. The thin line spans the observed minimum to maximum.",15,SLATE)
    p.text(34,674,"With 18 blocks, nearest-rank p95 and p99 both equal the maximum. Refusals contribute no answer latency.",15,SLATE)
    return p.finish()


def budget(summary):
    p=Plot(1050,620,"Which strategies answered at each allowance?",
           "Each cell combines one Rust probe and one HTTP probe at the stated query allowance. Span answered at two MiB. Neither stock nor unset answered, even at one GiB.")
    p.text(34,36,"WDBENCH    /    POSITIVE RETURN    /    DIAGNOSTIC",14,TEAL,700)
    p.text(34,77,"Smallest tested allowance with a correct answer",31,INK,700)
    p.text(34,110,"One request per API and cell. Rust appears first, HTTP second. Each match returned all 235 expected rows.",16,SLATE)
    p.text(40,151,"Strategy",16,INK,700)
    lookup={(c["arm"],c["budget_mib"],c["api"]):c for c in summary["target"] if c["phase"]=="diagnostic"}
    for j,b in enumerate(BUDGETS):
        p.text(269+j*166,151,f"{b:,} MiB",16,INK,700,"middle")
    for i,arm in enumerate(ARMS):
        y=180+i*43
        color=TEAL if arm=="T" else INK
        p.text(40,y+6,arm,17,color,700)
        p.text(72,y+6,LABELS[arm],17,color,700 if arm=="T" else 400)
        for j,b in enumerate(BUDGETS):
            for k,api in enumerate(("ids","http")):
                x=189+j*166+80*k
                ok = lookup[arm,b,api]["status"]=="match"
                p.rect(x,y-17,77,34,"#d7f1e6" if ok else "#faeade",5)
                p.text(x+38,y+5,"Match" if ok else "Limit",14,TEAL if ok else RUST,700,"middle")
    p.line(34,550,1016,550)
    p.text(34,578,"Limit means a query memory refusal. The allowance excludes the engine cache. All matches used the assigned kernel.",15,SLATE)
    p.text(34,601,"No allowance between adjacent columns was tested. The single probes cannot establish exact allocation thresholds.",15,SLATE)
    return p.finish()


def charts(summary):
    return {"rust.svg":latency(summary,"ids"), "http.svg":latency(summary,"http"), "budget.svg":budget(summary)}
