"""Static SVG for a sealed matched-pso-merge-1 result. Standard library, Python 3.12."""
from collections import Counter
from hashlib import sha256
from html import escape
from itertools import permutations, product
import json
from math import isclose, log
from pathlib import Path
import re

__all__ = ['svg']
_LAYOUT = ('dense', 'skew', 'mixture')
_API = ('ids', 'http')
_PASS = ('first', 'repeat')
_ARM = ('main', 'off', 'fence')
_PAIRS = (('main', 'off'), ('off', 'fence'), ('main', 'fence'))
_BLOCK = range(6)
_PHASE = range(4)


def _check(ok, msg):
    if not ok:
        raise ValueError(msg)


def _num(x):
    return type(x) is int and 0 <= x < (1 << 64)


def _matches(x, y):
    return type(x) in (int, float) and isclose(x, y, rel_tol=1e-12)


def _index(rows, fields, keys):
    wanted = set(keys)
    _check(type(rows) is list and len(rows) == len(wanted), 'wrong row count')
    out = {}
    for r in rows:
        key = tuple(r[k] for k in fields)
        _check(key in wanted and key not in out, 'unknown or duplicate cell')
        out[key] = r
    return out


def _coverage(g):
    _check(type(g['passed']) is bool and type(g['issues']) is list, 'invalid gate')
    for k, n in (('sessions',108), ('calls',864)):
        _check(_num(g['assigned_'+k]) and g['assigned_'+k] == n, 'wrong denominator')
    valid, clean = g['valid_calls'], g['clean_sessions']
    _check(_num(valid) and _num(clean) and 8*clean <= valid <= 864, 'inconsistent gate counts')
    cells = _index(g['coverage'], ('mode','layout','cache','arm'),
                   product(_API, _LAYOUT, _PASS, _ARM))
    counts = {}
    for key,r in cells.items():
        s = r['statuses']
        _check(_num(r['assigned']) and r['assigned'] == 24 and type(s) is dict
               and all(_num(v) and v > 0 for v in s.values()) and sum(s.values()) == 24,
               'bad coverage cell')
        ok = s.get('ok',0)
        absent = s.get('missing',0) + s.get('unissued',0)
        counts[key] = (ok, 24-ok-absent, absent)
    _check(valid <= sum(row[0] for row in counts.values()), 'verified more calls than completed')
    _check(g['passed'] == (clean == 108 and valid == 864 and not g['issues']),
           'contradictory gate')
    return counts


def _reuse(table, key, value):
    _check(table.setdefault(key, value) == value, 'mismatched repeated observation')


def _pair(c, workers, plans):
    ref, candidate = c['reference'], c['candidate']
    api, layout, cache = c['mode'], c['layout'], c['cache']
    _check(c['clock'] == api + '_ns', 'wrong clock')
    _check(type(c['blocks']) is list and len(c['blocks']) == 6, 'expected six blocks')
    samples, totals, orders, losses = [], [], set(), {}
    ties = 0
    for i, block in enumerate(c['blocks']):
        _check(_num(block['block']) and block['block'] == i, 'wrong block order')
        order, phases = tuple(block['order']), tuple(block['phases'])
        _check(len(phases) == 4 and all(_num(p) and p == (phases[0]+j)%4
                                       for j,p in enumerate(phases)), 'invalid phase rotation')
        _check(len(order) == 3 and set(order) == set(_ARM), 'invalid arm order')
        orders.add(order)
        _reuse(plans, (api,layout,i), (order,phases))
        earlier = order.index(candidate) < order.index(ref)
        _check(block['candidate_first'] is earlier, 'incorrect arm precedence')
        a,b = block['a_ns'], block['b_ns']
        for arm,name,ts in ((ref,block['reference_id'],a),(candidate,block['candidate_id'],b)):
            _check(type(name) is str and name and type(ts) is list and len(ts) == 4
                   and all(_num(t) and t > 0 for t in ts), 'invalid worker values')
            _reuse(workers, (api,layout,i,arm), name)
            _reuse(plans, (api,layout,i,arm,cache), tuple(ts))
        dots = [0]*4
        for j,(x,y) in enumerate(zip(a,b,strict=True)):
            dots[phases[j]] = (y > x) - (y < x)
            ties += x == y
            if x < y:
                slot = j + (4 if cache == 'repeat' else 0)
                losses[i,slot,phases[j]] = [x,y]
        totals.append((sum(a),sum(b)))
        samples.append((earlier,dots,order,phases))
    _check(orders == set(permutations(_ARM)), 'missing Williams order')
    reported = {}
    for v in c['losses']:
        if c['clock'] in v['higher']:
            ix = v['block'], v['slot'], v['phase']
            _check(ix not in reported, 'duplicate loss')
            reported[ix] = v['higher'][c['clock']]
    _check(reported == losses, 'loss ledger mismatch')
    x, y = (sum(t[j] for t in totals) for j in (0,1))
    ag = c['aggregate']
    for k,v in (('reference',x),('candidate',y)):
        _check(ag[k]['n'] == 24 and ag[k]['total_ns'] == v, 'mismatched paired totals')
    _check(ag['slower_calls'] == len(losses) and ag['tied_calls'] == ties
           and _matches(ag['speedup'],x/y), 'paired summary mismatch')
    leave = [(y-b)/(x-a) for a,b in totals]
    incoming = c['sensitivity']['leave_one_block_out']
    _check(len(incoming) == 6 and all(_matches(s,1/r) for s,r in zip(incoming,leave)),
           'leave-one-block-out mismatch')
    return dict(x=x, y=y, ratio=y/x, leave=leave, dots=samples, lost=len(losses), ties=ties)


def _panel(analysis):
    fields = ('mode','layout','cache','reference','candidate')
    latency = _index(analysis['latency'], fields,
                     ((*k,a,b) for k in product(_API,_LAYOUT,_PASS) for a,b in _PAIRS))
    _index(analysis['lifetime'], ('mode','layout','reference','candidate'),
           ((*k,a,b) for k in product(_API,_LAYOUT) for a,b in _PAIRS))
    plans, workers = {}, {}
    out = {key:_pair(v,workers,plans) for key,v in latency.items()}
    _check(len(workers) == len(set(workers.values())) == 108, 'worker reused')
    return out


_W, _H, _LEFT, _COL = 900, 606, 152, 244
_INK, _SUB, _NEUTRAL = '#132638', '#42576a', '#51677a'
_LOSS, _GAIN = '#a53f11', '#075e85'
_PALE, _GRID = '#e8f0f5', '#c2cfd8'


class _Canvas:
    def __init__(self, title, desc, pins):
        self.buf = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="7in" height="{7*_H/_W:.5f}in" '
            f'viewBox="0 0 {_W} {_H}" role="img" aria-label="{escape(title)}">',
            f'<title>{escape(title)}</title>', f'<desc>{escape(desc)}</desc>',
            '<metadata>' + escape(json.dumps(pins, sort_keys=True)) + '</metadata>',
            '<g font-family="Helvetica,Arial,sans-serif" fill="'+_INK+'">'
        ]
        self.box(0,0,_W,_H,'#ffffff')

    def group(self, title):
        self.buf.append(f'<g><title>{escape(title)}</title>')

    def close(self):
        self.buf.append('</g>')

    def box(self,x,y,w,h,fill):
        self.buf.append(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}"/>')

    def line(self,x,y,xx,yy,color=_GRID,width=1):
        self.buf.append(f'<path d="M{x:g} {y:g}L{xx:g} {yy:g}" fill="none" stroke="{color}" '
                        f'stroke-width="{width:g}"/>')

    def mark(self,x,y,sign):
        if sign > 0:
            self.box(x-2.25,y-2.25,4.5,4.5,_LOSS)
        elif sign < 0:
            self.buf.append(f'<circle cx="{x:g}" cy="{y:g}" r="2" fill="{_GAIN}"/>')
        else:
            self.line(x-2.1,y,x+2.1,y,_INK,1)
            self.line(x,y-2.1,x,y+2.1,_INK,1)

    def diamond(self,x,y,color):
        self.buf.append(f'<path d="M{x:g} {y-5:g}l5 5-5 5-5-5Z" fill="{color}"/>')

    def label(self,x,y,s,size=14,weight=400,color=_INK,align='start'):
        self.buf.append(f'<text x="{x:g}" y="{y:g}" font-size="{size:g}" font-weight="{weight}" '
                        f'fill="{color}" text-anchor="{align}">{escape(str(s))}</text>')

    def finish(self):
        self.close()
        return ('\n'.join(self.buf + ['</svg>',''])).encode('utf-8')


def _span(rows):
    limit = max(max(v,1/v) for c in rows.values() for v in [c['ratio'],*c['leave']])
    for bound in (1.05,1.1,1.2,1.25,1.5,2,3,5,10,20,50,100):
        if limit <= bound:
            return bound
    return 10 ** len(str(int(limit)))


def _tick(v):
    if v < .01 or v > 100:
        return '1e' + str(round(log(v)/log(10)))
    return f'{v:.2f}'.rstrip('0').rstrip('.')


def _ratio(x,y):
    r = y/x
    if x == y:
        return '1.000'
    if abs(r-1) < .0005:
        return '<1' if y < x else '>1'
    if r < .001:
        return '<.001'
    if r >= 1000:
        return '>999'
    return f'{r:.3f}' if r < 9.9995 else f'{r:.1f}'


def _paired(canvas,x,y,row,span):
    def location(r):
        return x+58+38*log(r)/log(span)

    a,b = row['x'],row['y']
    color = _LOSS if b > a else _GAIN if b < a else _INK
    lo,hi = min(row['leave']),max(row['leave'])
    canvas.group(f"Candidate {b} ns / reference {a} ns. Losses {row['lost']} of 24. "
                 f"Ties {row['ties']}. Omit one block from 0 to 5 in sequence. " +
                 ', '.join(f'{r:.7g}' for r in row['leave']))
    canvas.line(x+20,y,x+96,y,_GRID)
    canvas.line(x+58,y-15,x+58,y+15,'#899aa8',1.2)
    ll,rr = location(lo),location(hi)
    canvas.line(ll,y,rr,y,_INK,2)
    for edge in (ll,rr):
        canvas.line(edge,y-3.7,edge,y+3.7,_INK,1.4)
    canvas.diamond(location(row['ratio']),y,color)
    canvas.label(x+130,y+5,_ratio(a,b),14,700,color,'middle')
    canvas.label(x+172,y+5,row['lost'],14,700,_LOSS if row['lost'] else _SUB,'middle')
    for i,(earlier,signs,order,phases) in enumerate(row['dots']):
        cx = x+194+8*i
        called = ', '.join(order)
        sequence = ', '.join(map(str,phases))
        outcomes = ', '.join({1:'loss',0:'tie',-1:'gain'}[v] for v in signs)
        canvas.group(f'Block {i}. Arms {called}. Execution order {sequence}. Phases 0–3 {outcomes}.')
        for p,sign in enumerate(signs):
            canvas.mark(cx,y+(p-1.5)*5.4,sign)
        if earlier:
            canvas.line(cx-3,y+12.8,cx+3,y+12.8,_INK,1.5)
        canvas.close()
    canvas.close()


def _missing(canvas,x,y,counts):
    offset = x+12
    for n,col in zip(counts,(_NEUTRAL,_LOSS,_GRID)):
        if n:
            canvas.box(offset,y-4,3*n,8,col)
        offset += 3*n
    for j,(value,dx) in enumerate(zip(counts,(114,165,216))):
        warn = j > 0 and value > 0
        canvas.label(x+dx,y+5,value,14,700 if warn else 400,_LOSS if warn else _INK,'middle')


def _header(canvas,g,span,fixture):
    title = 'Matched PSO joins' if span else 'Matched PSO joins · timing withheld'
    if fixture:
        title = 'Mock data · ' + ('PSO joins' if span else 'timing withheld')
    canvas.label(16,24,title,20,700)
    canvas.label(884,23,f"{g['clean_sessions']}/108 clean workers   ·   "
                 f"{g['valid_calls']}/864 verified calls",15,700,_SUB,'end')
    subtitle = ('24 pairs per cell   ·   6 blocks × 4 phases   ·   Candidate time ÷ reference time   ·   Above 1 is slower'
                if span else '24 assigned calls per cell   ·   Transport outcomes by arm   ·   Verification and worker issues appear below')
    canvas.label(16,44,subtitle,14,400,_SUB)
    canvas.line(16,52,884,52,_INK,1.25)
    canvas.label(16,90,'Layout',13,700,_SUB)
    canvas.label(90,90,'Pass',13,700,_SUB)
    heads = ('Trial off / main', 'Fence / trial off', 'Fence / main') if span else ('Main', 'Trial off', 'Fence')
    for j,head in enumerate(heads):
        x = _LEFT + j*_COL
        canvas.label(x+122,71,head,16,700,_INK,'middle')
        sub = ((20,_tick(1/span)),(58,'1'),(96,_tick(span)),(130,'Ratio'),(172,'Lost'),(214,'B0–5')) if span else (
               (47,'Outcomes'),(114,'OK'),(165,'Failed'),(216,'Absent'))
        for dx,txt in sub:
            canvas.label(x+dx,90,txt,12.5,700,_SUB,'middle')
        canvas.line(x,57,x,96,_GRID)


def _body(canvas,rows,span):
    for m,api in enumerate(_API):
        top = 98+204*m
        label = ('EMBEDDED RUST     ·     ID return' if api=='ids' else
                 'HTTP     ·     Complete response bytes')
        canvas.box(16,top,868,24,_PALE)
        canvas.label(24,top+17,label,14,700)
        start = top+24
        for j in range(3):
            x = _LEFT+_COL*j
            canvas.line(x,start,x,start+180)
        for i,layout in enumerate(_LAYOUT):
            y = start+60*i
            canvas.label(16,y+35,layout.capitalize(),14,700)
            canvas.line(83,y+30,884,y+30,'#e0e7ec',.8)
            canvas.line(16,y+60,884,y+60)
            for k,cache in enumerate(_PASS):
                cy = y+15+30*k
                canvas.label(90,cy+5,cache.capitalize(),14,400,_SUB)
                for j in range(3):
                    x = _LEFT+_COL*j
                    key = (api,layout,cache)
                    if span:
                        ref,arm = _PAIRS[j]
                        canvas.group(f'{api} {layout} {cache}. Candidate {arm}, reference {ref}.')
                        _paired(canvas,x,cy,rows[(*key,ref,arm)],span)
                    else:
                        arm = _ARM[j]
                        ok,bad,miss = rows[(*key,arm)]
                        canvas.group(f'{api} {layout} {cache} {arm}. {ok} OK, {bad} other, {miss} absent.')
                        _missing(canvas,x,cy,(ok,bad,miss))
                    canvas.close()
    canvas.line(16,506,884,506,_INK,1.25)


def _key(canvas):
    canvas.line(18,524,42,524,_INK,2)
    canvas.diamond(30,524,_INK)
    canvas.label(50,529,'Ratio of sums, log axis',14,700)
    for x,sign,txt in ((235,1,'Slower (lost)'),(380,-1,'Faster'),(485,0,'Tie')):
        canvas.mark(x,524,sign)
        canvas.label(x+11,529,txt,14,700)
    canvas.line(566,527,578,527,_INK,1.7)
    canvas.label(587,529,'Candidate ran before the reference',14,700)
    canvas.label(16,550,'Whiskers span the six ratios obtained by dropping one block at a time. They show sensitivity. No confidence intervals.',14)
    canvas.label(16,571,'Lost counts slower calls out of 24. Blocks 0–5 run left to right, phases 0–3 top to bottom. All six arm orders occur once.',14)
    canvas.label(16,592,'First and repeat use the same four-query rotation in a fresh worker. OS caches stay in place. Contrasts reuse calls.',14)


def _failure_key(canvas,g,counts):
    for x,col,txt in ((16,_NEUTRAL,'OK transport'),(223,_LOSS,'Other recorded outcomes'),
                      (505,_GRID,'Missing or unissued')):
        canvas.box(x,519,19,9,col)
        canvas.label(x+28,529,txt,14,700)
    ok = sum(row[0] for row in counts.values())
    canvas.label(16,550,f"{ok} calls returned OK. {ok-g['valid_calls']} of these lacked valid call evidence. "
                 f"{108-g['clean_sessions']} workers were absent or failed checks.",14)
    canvas.label(16,571,f"The gate logged {len(g['issues'])} issue records. See the ledger for proof failures, "
                 "worker exits and assignment errors.",14)
    canvas.label(16,592,'First and repeat each cover four planned calls per worker. This panel omits timing across all arms.',14)


def svg(result, *, fixture=False):
    """Return deterministic UTF-8 SVG bytes. Supply the unmodified pso_merge result."""
    _check(result['schema'] == 'matched-pso-merge-1', 'unsupported schema')
    pins = result['canonical_sha256']
    _check(type(pins) is dict and set(pins) == {'plan','observed','expected'}
           and all(type(v) is str and re.fullmatch('[a-f0-9]{64}',v) for v in pins.values()),
           'missing canonical hashes')
    g = result['gate']
    coverage = _coverage(g)
    if g['passed']:
        rows = _panel(result['analysis'])
        span = _span(rows)
        title = 'Paired latency losses in matched PSO joins'
        desc = ('Ratios of summed candidate to reference latency and slower calls out of 24 pairs. '
                'Rust times stop at ID return. HTTP times stop at complete response bytes. '
                'Squares show losses and circles show gains. Plus signs show ties. '
                'Whiskers show leave-one-block-out sensitivity.')
    else:
        _check(result['analysis'] is None, 'analysis present after failed gate')
        rows, span = coverage, None
        title = 'Timing withheld for matched PSO joins'
        desc = 'Transport outcomes for every scheduled arm. Consult the issue ledger for verification errors.'
    canvas = _Canvas(('Mock data. ' if fixture else '')+title,desc,pins)
    _header(canvas,g,span,fixture)
    _body(canvas,rows,span)
    if span:
        _key(canvas)
    else:
        _failure_key(canvas,g,coverage)
    return canvas.finish()


def _unique(items):
    out = dict(items)
    _check(len(out) == len(items),'duplicate key')
    return out


def _nonfinite(_):
    raise ValueError('non-finite number')


def _main():
    from argparse import ArgumentParser
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('report',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--sha256',help='optional detached SHA-256 of the input JSON bytes')
    cli.add_argument('--fixture',action='store_true',help='label synthetic validation data')
    args = cli.parse_args()
    try:
        data = args.report.read_bytes()
        if args.sha256 is not None:
            _check(sha256(data).hexdigest() == args.sha256, 'input hash mismatch')
        source = json.loads(data.decode('utf-8'),object_pairs_hook=_unique,parse_constant=_nonfinite)
        json.dumps(source,allow_nan=False)
        body = svg(source,fixture=args.fixture)
    except (ValueError,KeyError,TypeError,IndexError,ArithmeticError):
        cli.error('invalid, inconsistent or hash-mismatched input')
    with args.output.open('xb') as file:
        file.write(body)


if __name__ == '__main__':
    _main()
