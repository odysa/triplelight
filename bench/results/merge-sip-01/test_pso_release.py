"""In-memory structural and arithmetic controls. No worker, data, or benchmark timings."""
import json
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pso_merge import merge
from pso_release import release, replay

LAYOUTS = ('dense','skew','mixture')
ARMS = ('main','off','fence')


def digest(text):
    return sha256(text.encode()).hexdigest()


def fixture():
    plan, observed = [], []
    files = {f'q{j}.rq':dict(sha256=digest(f'query {j}\n'), bytes=8) for j in range(4)}
    files.update({d+'.nt':dict(sha256=digest('fixture '+d), bytes=9011200) for d in LAYOUTS})
    answers = [dict(layout=d, phase=j, rows=40960, bag_sha256=digest(f'bag {d} {j}'))
               for d in LAYOUTS for j in range(4)]
    for block,order in enumerate(permutations(ARMS)):
        phases = [(block+j)%4 for j in range(4)]
        for layout in LAYOUTS:
            for mode in ('ids','http'):
                for pos,arm in enumerate(order):
                    name = f'b{block}-{layout}-{mode}-{arm}'
                    plan.append(dict(id=name, block=block, layout=layout, mode=mode, arm=arm,
                                     position=pos, phases=phases.copy()))
                    calls, proofs = [], []
                    for i,p in enumerate(phases*2):
                        h = digest(f'body {layout} {p}')
                        c = dict(slot=i, case=p, status='ok', file=f'{i:03d}.srj', bytes=100,
                                 input_sha256=files[f'q{p}.rq']['sha256'],
                                 query_sha256=digest(f'query {p}'), sha256=h)
                        ns = {'main':100,'off':125,'fence':50}[arm] * (p+1) * (2 if i<4 else 1)
                        if mode == 'ids':
                            c.update(ids_ns=ns, id_rows=40960, declared_bytes=100)
                        else:
                            ns *= 10
                            c.update(http_ns=ns, http_status=200, framing='chunked')
                        c['wall_ns'] = ns+300
                        calls.append(c)
                        proofs.append(dict(slot=i, sha256=h, layout=layout, phase=p, rows=40960,
                                           bag_sha256=digest(f'bag {layout} {p}')))
                    report = dict(schema='pso-worker-1', calls=calls, mode=mode, clock=mode+'_ns',
                                  controls={'TL_MERGE_SIP':'fence'} if arm=='fence' else {},
                                  startup_ns=1000, session_ns=4000+sum(r['wall_ns'] for r in calls),
                                  startup_s=30, timeout_s=60, grace_s=2, triples=196608, rows=40960,
                                  id_row_cap=100000, platform='darwin', cache_mib=256, memory_mib=1024,
                                  max_bytes=32<<20, rayon_threads=1, status='ok', transport_ok=True,
                                  pid=1000+len(plan), peak_bytes=1200 if arm=='fence' else 1000,
                                  stop='eof' if mode=='ids' else 'SIGTERM',
                                  exit_code=0 if mode=='ids' else -15, cpu_us=30, user_us=24,
                                  system_us=6, minflt=1, majflt=0, inblock=0, oublock=0, nvcsw=0, nivcsw=1)
                    observed.append(dict(id=name, report=report, proofs=proofs))
    return plan, observed, dict(answers=answers, files=files)



def pin(payload):
    return sha256(payload).hexdigest()


def encode(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')


class PublicPacket(unittest.TestCase):
    def setUp(self):
        self.plan,self.obs,self.expected = fixture()
        self.secret = 'private_marker'
        self.plan[0]['id'] = self.obs[0]['id'] = 'canary/'+self.secret
        self.obs[0]['report'].update(pid=99889988,stderr=self.secret)
        self.obs[0]['report']['calls'][0]['untrusted'] = self.secret
        self.obs[0]['proofs'][0]['raw'] = self.secret
        self.expected['answers'][0]['value'] = self.secret
        self.expected['files']['q0.rq']['origin'] = self.secret
        self.plan[0]['extra'] = self.secret
        self.args = self.plan,self.obs,self.expected

    def run_both(self):
        raw = merge(*self.args)
        blob = release(*self.args,grade=raw,fixture=True,pins={'registration':digest('example')})
        report,plot = replay(blob,pin(blob))
        for forbidden in (self.secret,'canary/','99889988','"pid"', '.srj','.rq','.nt','urn:','/'):
            self.assertNotIn(forbidden.encode(),blob)
        self.assertNotIn(self.secret.encode(),encode(report))
        self.assertNotIn(self.secret.encode(),plot)
        self.assertIn(b'Mock data',plot)
        self.assertEqual(report['gate']['passed'],raw['gate']['passed'])
        self.assertEqual(json.loads(blob)['report_sha256'],pin(encode(report)))
        self.assertEqual(json.loads(blob)['svg_sha256'],pin(plot))
        return blob,report,plot

    def test_complete(self):
        blob,report,_ = self.run_both()
        self.assertTrue(report['gate']['passed'])
        self.assertEqual(report['gate']['valid_calls'],864)
        self.assertEqual(len(report['analysis']['latency']),36)
        self.assertEqual(len(report['analysis']['lifetime']),18)
        self.assertEqual(blob,release(*self.args,fixture=True,pins={'registration':digest('example')}))
        self.assertEqual(report['analysis']['latency'][0]['blocks'][0]['reference_id'],'w000')

    def test_typed_failure(self):
        self.obs[0]['proofs'][0]['bag_sha256'] = digest('wrong')
        _,report,plot = self.run_both()
        self.assertEqual(report['gate']['valid_calls'],863)
        self.assertIsNone(report['analysis'])
        self.assertIn(b'timing withheld',plot)
        self.assertIn('answer_evidence',report['gate']['issues'][0]['slots'][0]['reasons'])

    def test_transport_missing_and_unknown(self):
        worker = self.obs[0]['report']
        worker.update(status=self.secret,transport_ok=False,controls={self.secret:'x'})
        worker['calls'][5].update(status='client_timeout',failure_ns=999)
        worker['calls'][6] = dict(status='unissued')
        worker['calls'][7] = dict(status=self.secret)
        self.obs[0]['proofs'] = self.obs[0]['proofs'][:5]
        self.obs[1]['report'] = None
        self.obs.append(dict(id=self.secret))
        _,r,_ = self.run_both()
        self.assertIsNone(r['analysis'])
        self.assertEqual(r['gate']['valid_calls'],853)
        self.assertEqual(r['gate']['clean_sessions'],106)
        findings = next(x for x in r['gate']['issues'] if x.get('id')=='w000')
        self.assertEqual(findings['worker_status'],'other')
        self.assertEqual([row['status'] for row in findings['slots']],
                         ['client_timeout','unissued','other'])

    def test_missing_worker_and_reorder(self):
        self.obs.pop()
        self.obs[0],self.obs[1] = self.obs[1],self.obs[0]
        self.obs.append(self.obs[1])
        _,r,_ = self.run_both()
        self.assertIsNone(r['analysis'])
        self.assertEqual(r['gate']['clean_sessions'],107)
        issues = [x.get('problem') for x in r['gate']['issues']]
        self.assertIn('observation_order',issues)
        self.assertIn('duplicate_or_unknown_observation',issues)

    def test_bad_file_and_worker_id(self):
        self.obs[0]['report']['calls'][2]['file'] = self.secret
        self.obs[1]['report']['pid'] = 0
        _,r,_ = self.run_both()
        self.assertIsNone(r['analysis'])
        self.assertEqual(r['gate']['clean_sessions'],106)
        self.assertEqual(r['gate']['valid_calls'],863)

    def test_private_grade_and_pins(self):
        with self.assertRaises(ValueError):
            release(*self.args,grade={},fixture=True)
        with self.assertRaises(ValueError):
            release(*self.args,pins={'unregistered':digest('test')},fixture=True)
        with self.assertRaises(ValueError):
            release(*self.args,pins={'trial_git':self.secret},fixture=True)

    def test_detached_hash_and_duplicate_keys(self):
        blob = release(*self.args,fixture=True)
        with self.assertRaises(ValueError):
            replay(blob,digest('wrong'))
        for invalid in (blob+b' ',b'{"fixture":true,'+blob[1:]):
            with self.assertRaises(ValueError):
                replay(invalid,pin(invalid))

    def test_even_rehashed_extras_and_stale_receipts_rejected(self):
        blob = release(*self.args,fixture=True)
        for k in ('unexpected','extra','edited','code','report','plot','proof'):
            p = json.loads(blob)
            worker = p['inputs']['observations'][0]
            if k == 'unexpected':
                p[self.secret] = True
            elif k == 'extra':
                worker['worker']['calls'][0]['path'] = self.secret
            elif k == 'edited':
                worker['worker']['calls'][0]['ids_ns'] += 1
            elif k == 'code':
                p['code_sha256']['merger'] = digest('changed')
            elif k == 'report':
                p['report_sha256'] = digest('changed')
            elif k == 'plot':
                p['svg_sha256'] = digest('changed')
            else:
                worker['proofs'][0]['ok'] = False
            invalid = encode(p)
            with self.subTest(k=k), self.assertRaises(ValueError):
                replay(invalid,pin(invalid))


if __name__ == '__main__':
    unittest.main()
