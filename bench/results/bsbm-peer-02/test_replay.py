"""Independent arithmetic and refusal checks for the released observations."""
import csv
import gzip
from itertools import combinations
import json
from math import ceil, exp, fsum, log
from pathlib import Path
from statistics import median
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger
import replay


def contents(name):
    return (ledger.HERE / name).read_bytes()


def table(raw):
    return list(csv.DictReader(raw.decode('ascii').splitlines(), delimiter='\t'))


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.processes = contents('processes.tsv')
        cls.raw = gzip.decompress(contents('calls.tsv.gz'))
        cls.ref = ledger.reference(contents('reference.tsv'))
        cls.data = json.loads(contents('results.json'))
        cls.clocks = {}
        cls.native = {}
        for p in table(cls.processes):
            cls.clocks[p['trial'], p['job']] = p
        for c in table(cls.raw):
            series = cls.native.setdefault((c['trial'], c['job']), {})
            series.setdefault(c['label'], []).append(int(c['native_ns']))

    def test_reproduction(self):
        for file, value in replay.products(ledger.read()).items():
            self.assertEqual(contents(file), value, file)
        self.assertEqual(len(self.clocks), 52)
        self.assertEqual(len(table(self.raw)), 4116)
        self.assertEqual(len(ET.fromstring(contents('mix.svg')).findall('.//{*}circle')), 19)

    def test_pairing(self):
        rows = table(contents('blocks.tsv'))
        self.assertEqual(len(rows), 36)
        for row in rows:
            which, idx = row['trial'], row['block']
            a, b = [(which, f'b{idx}-{letter}') for letter in row['ratio'].split('/')]
            x, y = (int(self.clocks[k]['wall_ns']) for k in (a, b))
            self.assertAlmostEqual(x / y, float(row['wall']), places=9)
            delta = sum(int(row[k + '_difference_ns']) for k in ('opening','first','later','drop','remaining'))
            self.assertEqual(delta, x - y)
            for name, reduce in [('first', lambda v: v[0]), ('warm', lambda v: median(v[2:])), ('six', sum)]:
                ratios = [reduce(v) / reduce(self.native[b][q]) for q, v in self.native[a].items()]
                self.assertEqual(sum(r > 1 for r in ratios), int(row[name + '_wins']))
                self.assertEqual(sum(r == 1 for r in ratios), int(row[name + '_ties']))
                expected = exp(fsum(log(r) for r in ratios) / len(ratios))
                self.assertAlmostEqual(float(row[name + '_geo']), expected, places=9)

    def test_sensitivity(self):
        rows = table(contents('omissions.tsv'))
        queries = sorted(self.native['full', 'b1-P'])
        expected = [s for n in (0, 1, 2) for s in combinations(queries, n)]
        reversed_cases = []
        for r, group in zip(rows, expected, strict=True):
            self.assertEqual(tuple(q for q in [r['omit_1'], r['omit_2']] if q != '-'), group)
            ratios = []
            for i in range(1, 7):
                pair = []
                for role in 'OP':
                    key = ('full', f'b{i}-{role}')
                    observed = self.native[key]
                    overhead = int(self.clocks[key]['wall_ns']) - sum(map(sum, observed.values()))
                    pair.append(overhead + sum(sum(v) for q, v in observed.items() if q not in group))
                ratios.append(pair[0] / pair[1])
                self.assertAlmostEqual(ratios[-1], float(r['block_' + str(i)]), places=9)
            self.assertAlmostEqual(median(ratios), float(r['median']), places=9)
            if median(ratios) < 1:
                reversed_cases.append(group)
        self.assertEqual(reversed_cases, [('q010', 'q013')])

    def test_latency(self):
        for panel, roster in [('full', 20), ('omitted', 18)]:
            record = self.data['trials'][panel]
            self.assertEqual(record['workload']['matched'], 108 * roster)
            for arm in 'FPO':
                metrics = record['arms'][arm]
                keys = [(panel, f'b{i}-{arm}') for i in range(1, 7)]
                series = [v for k in keys for v in self.native[k].values()]
                for name, sl in [('all', slice(None)), ('first', slice(1)), ('3_to_6', slice(2, 6))]:
                    ns = sorted(x for v in series for x in v[sl])
                    observed = metrics['native_' + name]
                    self.assertEqual(observed['count'], len(ns))
                    for p in (50,95,99):
                        self.assertEqual(observed[f'p{p}_ns'], ns[ceil(len(ns) * p / 100) - 1])
                elapsed = sum(int(self.clocks[k]['wall_ns']) for k in keys)
                self.assertAlmostEqual(metrics['calls_per_worker_second'], 36*roster*1e9/elapsed, places=8)
                self.assertEqual(metrics['max_rss_kib'], max(int(self.clocks[k]['rss_kib']) for k in keys))
                self.assertEqual(metrics['max_cgroup_bytes'],
                                 max(int(self.clocks[k]['cgroup_peak_bytes']) for k in keys))
                self.assertEqual(metrics['first_sum_ns'], sum(v[0] for v in series))

    def test_known_results(self):
        for trial, ratio, wins, first, warm in [('full',4.5421695021,6,39,120),
                                               ('omitted',0.9942906264,3,30,108)]:
            scores = self.data['trials'][trial]['comparisons']['O/P']
            self.assertEqual((scores['wall_median'],scores['wall_wins']), (ratio,wins))
            self.assertEqual((scores['first_wins'],scores['warm_wins']), (first,warm))
        self.assertEqual(self.data['fixed_trace']['selected']['median'], 0.8972955254)

    def test_readme(self):
        lines = contents('README.md').decode().splitlines()
        observed = [r for r in lines if r.startswith(('| 20 |', '| 18 |'))]
        expected = []
        for trial, n in [('full', 20), ('omitted', 18)]:
            for arm in 'FPO':
                row = self.data['trials'][trial]['arms'][arm]
                latency = row['native_all']
                fields = [str(n), arm, f"{row['matched']}/{row['assigned']}",
                          f"{row['median_open_ns']/1e6:.2f}"]
                fields.extend(f"{latency[k]/1e6:.3f}" for k in ('p50_ns', 'p95_ns', 'p99_ns'))
                fields.extend([f"{row['calls_per_worker_second']:.1f}", f"{row['max_rss_kib']/1024:.1f}"])
                expected.append('| ' + ' | '.join(fields) + ' |')
        self.assertEqual(observed, expected)

    def test_preparation_table(self):
        lines = contents('METHODS.md').decode().splitlines()
        for job in ledger.PREP + ledger.GATES:
            fields = [job]
            for trial in ledger.TRIALS:
                row = self.clocks[trial,job]
                fields.extend([f"{int(row['wall_ns'])/1e6:.2f}", f"{int(row['rss_kib'])/1024:.1f}",
                               f"{int(row['cgroup_peak_bytes'])/1048576:.1f}"])
            self.assertIn('| ' + ' | '.join(fields) + ' |', lines)

    def test_changed_grade(self):
        lines = self.raw.splitlines(keepends=True)
        for raw in (b''.join(lines[:-1]), self.raw + lines[-1],
                    self.raw.replace(b'q001\t1\t', b'q001\t2\t', 1),
                    self.raw.replace(self.ref['gate'][1].encode(), b'0'*64, 1),
                    self.raw.replace(self.ref['q024'][1].encode(), b'1'*64, 1),
                    self.raw.replace(b'full\tb1-P', b'full\tb1-F', 1),
                    self.raw.replace(b'omitted\tb6-O', b'full\tb6-O', 1)):
            self.assertNotEqual(raw, self.raw)
            with self.assertRaises(ValueError):
                ledger.decode(self.processes, gzip.compress(raw), self.ref)
        with self.assertRaises(ValueError):
            ledger.decode(self.processes, contents('calls.tsv.gz')+b'garbage', self.ref)

    def test_changed_process(self):
        data = self.processes.splitlines()
        header = data[0].decode().split('\t')
        for key, value in [('status','timeout'), ('exit','1'), ('oom','1'), ('oom_kill','1'),
                           ('open_ns','-'), ('cgroup_peak_bytes',str(13<<30)), ('job','b2-P'),
                           ('wall_ns','1'), ('wall_ns',str(1801*10**9))]:
            cells = data[9].decode().split('\t')
            cells[header.index(key)] = value
            corrupt = self.processes.replace(data[9], '\t'.join(cells).encode())
            with self.assertRaises(ValueError):
                ledger.decode(corrupt, contents('calls.tsv.gz'), self.ref)


if __name__ == '__main__':
    unittest.main()
