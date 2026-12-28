"""Release and replay the matched PSO ledger without transporting private payloads."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import pso_merge
import pso_plot

__all__ = ['release', 'replay']
_SCHEMA = 'matched-pso-public-1'
_N = ('q0.rq','q1.rq','q2.rq','q3.rq','dense.nt','skew.nt','mixture.nt')
_LAYOUT = ('dense','skew','mixture')
_ARM = ('main','off','fence')
_API = ('ids','http')
_STATUS = frozenset("""
ok startup running unissued interrupted missing malformed other timeout client_timeout
memory_limit unsupported syntax storage_error unexpected_result error oversized_rows
oversized_bytes transport_error worker_failure bad_shutdown startup_exit bad_header
bad_frame truncated invalid_answer invalid_clock http_error duplicate_key wrong_id_rows
wrong_snapshot stats_not_off exited_between_requests
""".split())
_SWITCH = {'TL_MERGE_SIP':'fence'}
_PINS = frozenset("""
main_git trial_git registration schedule worker verifier main_ids main_http trial_ids trial_http
dense_snapshot skew_snapshot mixture_snapshot host_manifest build_manifest
""".split())
_RES = """
triples rows id_row_cap cache_mib memory_mib max_bytes rayon_threads
peak_bytes cpu_us user_us system_us startup_ns session_ns minflt majflt inblock
oublock nvcsw nivcsw
""".split()
_CALL = 'slot case bytes wall_ns ids_ns id_rows declared_bytes http_ns http_status failure_ns'.split()


def _need(ok):
    if not ok:
        raise ValueError('inconsistent or unsupported PSO release')


def _sha(data):
    return sha256(data).hexdigest()


def _json(data):
    return (json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=True,
                       allow_nan=False)+'\n').encode('ascii')


def _commit(x,size=64):
    _need(type(x) is str and len(x) == size and re.fullmatch('[a-f0-9]+',x))
    return x


def _enum(x, values):
    return x if type(x) is str and x in values else 'invalid'


def _status(x):
    if type(x) is not str or not re.fullmatch('[a-z0-9_]{1,60}',x):
        return 'malformed'
    return x if x in _STATUS else 'other'


def _u(x):
    return type(x) is int and 0 <= x < 2**64


def _fields(src, numbers, hashes=()):
    out = {}
    if type(src) is not dict:
        return out
    for k in numbers:
        if k in src:
            out[k] = src[k] if _u(src[k]) else None
    for k in hashes:
        if k in src:
            x = src[k]
            out[k] = x if type(x) is str and re.fullmatch('[0-9a-f]{64}', x) else None
    if 'status' in src:
        out['status'] = _status(src['status'])
    return out


def _proof(p):
    if type(p) is not dict:
        return {}
    out = _fields(p,('slot','phase','rows'),('sha256','bag_sha256'))
    if 'layout' in p:
        out['layout'] = _enum(p['layout'],_LAYOUT)
    for k in ('ok','verified'):
        if k in p:
            out[k] = p[k] is True
    return out


def _call(c,i):
    c = c if type(c) is dict else {}
    out = _fields(c,_CALL,('input_sha256','query_sha256','sha256'))
    if 'framing' in c:
        out['framing'] = _enum(c['framing'],('length','chunked'))
    out['body_slot_ok'] = c.get('file') == f'{i:03d}.srj'
    return out


def _worker(r):
    if type(r) is not dict or not r:
        return None
    out = _fields(r,_RES)
    for k,labels in (('mode',_API), ('clock',('ids_ns','http_ns')),
                     ('platform',('darwin','linux')), ('stop',('eof','SIGTERM','SIGKILL','already_exited'))):
        if k in r:
            out[k] = _enum(r[k],labels)
    if 'exit_code' in r:
        v = r['exit_code']
        out['exit_code'] = v if type(v) is int and -32768 <= v <= 32767 else None
    for k in ('timeout_s','grace_s','startup_s'):
        if k in r:
            v = r[k]
            out[k] = v if type(v) in (int,float) and 0 <= v <= 86400 else None
    c = r.get('controls')
    out.update(protocol_ok=r.get('schema') == 'pso-worker-1',
               pid_ok=_u(r.get('pid')) and r['pid'] > 0,
               transport_ok=r.get('transport_ok') is True,
               switch='plain' if c == {} else 'fence' if c == _SWITCH else 'invalid')
    calls = r.get('calls')
    out['calls'] = [_call(c,i) for i,c in enumerate(calls)] if type(calls) is list else []
    return out


def _restore(r):
    if r is None:
        return None
    a = dict(r)
    a['schema'] = 'pso-worker-1' if a.pop('protocol_ok') else None
    a['pid'] = int(a.pop('pid_ok'))
    a['controls'] = {'fence':_SWITCH, 'plain':{}, 'invalid':None}[a.pop('switch')]
    a['calls'] = []
    for i,raw in enumerate(r['calls']):
        c = dict(raw)
        c['file'] = f'{i:03d}.srj' if c.pop('body_slot_ok') else None
        a['calls'].append(c)
    return a


def _anon(i):
    return f'w{i:03d}'


def _reduce(plan,observed,expected):
    # The original merger validates every plan label, fixture metadata and expected answer first.
    ordinal = {s['id']:i for i,s in enumerate(plan)}
    slots = [{k:s[k] for k in ('block','position','layout','mode','arm','phases')} for s in plan]
    seen = []
    for item in observed:
        name = item.get('id') if type(item) is dict else None
        if type(name) is not str or name not in ordinal:
            seen.append(None)
            continue
        p = item.get('proofs')
        seen.append(dict(ordinal=ordinal[name],worker=_worker(item.get('report')),
                         proofs=[_proof(x) for x in p] if type(p) is list else None))
    files = [{k:expected['files'][f][k] for k in ('bytes','sha256')} for f in _N]
    answers = [{k:r[k] for k in ('layout','phase','rows','bag_sha256')} for r in expected['answers']]
    return dict(schedule=slots,observations=seen,fixtures=files,answers=answers)


def _expand(d):
    plan = [dict(s,id=_anon(i)) for i,s in enumerate(d['schedule'])]
    observed = []
    for row in d['observations']:
        if row is None:
            observed.append(None)
        else:
            i = row['ordinal']
            _need(_u(i) and i < len(plan))
            observed.append(dict(id=_anon(i),report=_restore(row['worker']),proofs=row['proofs']))
    expected = dict(files=dict(zip(_N,d['fixtures'],strict=True)),answers=d['answers'])
    return plan,observed,expected


def _normalize(grade,names):
    # Only worker aliases and non-protocol status spelling may differ in a valid replay.
    def walk(x):
        if type(x) is list:
            return [walk(v) for v in x]
        if type(x) is not dict:
            return x
        out = {}
        for k,v in x.items():
            if k in ('id','reference_id','candidate_id'):
                out[k] = names[v]
            elif k in ('status','worker_status'):
                out[k] = _status(v)
            elif k == 'statuses':
                counts = Counter()
                for label,n in v.items():
                    counts[_status(label)] += n
                out[k] = dict(counts)
            else:
                out[k] = walk(v)
        return out

    return walk([grade['gate'],grade['analysis']])


def _programs():
    return {k:_sha(Path(f).read_bytes()) for k,f in (
        ('merger',pso_merge.__file__),('plot',pso_plot.__file__),('release',__file__))}


def _pins(x):
    _need(type(x) is dict and set(x) <= _PINS)
    return {k:_commit(v,40 if k.endswith('_git') else 64) for k,v in x.items()}


def _render(inputs, commitments, pins, fixture):
    _need(type(fixture) is bool)
    _need(type(commitments) is dict and set(commitments) == {'plan','observed','expected','report'})
    source = {k:_commit(v) for k,v in commitments.items()}
    args = _expand(inputs)
    report = pso_merge.merge(*args)
    _need(_json(_reduce(*args)) == _json(inputs))
    picture = pso_plot.svg(report,fixture=fixture)
    packet = dict(schema=_SCHEMA, fixture=fixture, source_sha256=source, pins=_pins(pins),
                  inputs=inputs, code_sha256=_programs(), report_sha256=_sha(_json(report)),
                  svg_sha256=_sha(picture))
    return _json(packet),report,picture


def release(plan, observed, expected, *, grade=None, pins=None, fixture=False):
    """Return canonical packet bytes. Fail closed on any analytical change during reduction."""
    raw = pso_merge.merge(plan,observed,expected)
    if grade is not None:
        _need(_json(grade) == _json(raw))
    source = dict(raw['canonical_sha256'],report=_sha(_json(raw)))
    packet,public,_ = _render(_reduce(plan,observed,expected),source,
                              pins if pins is not None else {},fixture)
    names = {s['id']:_anon(i) for i,s in enumerate(plan)}
    _need(_json(_normalize(raw,names)) == _json([public['gate'],public['analysis']]))
    return packet


def _unique(kv):
    d = dict(kv)
    _need(len(d) == len(kv))
    return d


def _invalid(_):
    raise ValueError('nonfinite number')


def replay(blob, digest):
    """Check a detached packet hash, then return the public grade dict and SVG bytes."""
    try:
        _need(type(blob) is bytes and _sha(blob) == _commit(digest))
        p = json.loads(blob.decode('ascii'),object_pairs_hook=_unique,parse_constant=_invalid)
        _need(p['schema'] == _SCHEMA and p['code_sha256'] == _programs())
        regenerated,grade,picture = _render(p['inputs'],p['source_sha256'],p['pins'],p['fixture'])
        _need(regenerated == blob)
        return grade,picture
    except (KeyError,TypeError,AttributeError,IndexError,ArithmeticError,ValueError,RecursionError):
        raise ValueError('invalid or inconsistent public ledger') from None


def _main():
    from argparse import ArgumentParser
    cli = ArgumentParser(description='Verify a matched PSO public ledger and reproduce the figure.')
    cli.add_argument('ledger',type=Path)
    cli.add_argument('sha256')
    cli.add_argument('out',type=Path)
    args = cli.parse_args()
    try:
        report,svg = replay(args.ledger.read_bytes(),args.sha256)
    except ValueError:
        cli.error('ledger verification failed')
    args.out.mkdir(mode=0o700)
    for key,data in (('report.json',_json(report)),('paired.svg',svg)):
        with (args.out/key).open('xb') as f:
            f.write(data)


if __name__ == '__main__':
    _main()
