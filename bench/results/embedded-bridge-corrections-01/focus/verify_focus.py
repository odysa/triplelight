"""Contrast the paired production and decode runs, preserving full answer digests."""
from pathlib import Path
from statistics import median
import csv
import re
import sys

root = Path(__file__).resolve().parent
key = 'multiple_bgps/151'


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter='\t'))


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


audit, = [r for r in read(Path(sys.argv[1])) if r['panel']=='audit' and r['key']==key]
require(audit['state']=='ok', audit)
modes = ['ids-lift-1024', 'decode-lift-1024']
records = read(root/'relaxed.tsv')
require(len(records)==8, records)
for i,row in enumerate(records):
    t,p = divmod(i,2)
    require(row['mode']==modes[(p+t)%2] and (int(row['trial']),int(row['pos']))==(t,p),row)
    require(row['key']==key and row['answer']==audit['answer'] and row['state']=='ok', row)
    require(0 < int(row['peak']) <= 1<<20 and row['spill']=='0',row)
elapsed = []
for mode in modes:
    log = (root/f'relaxed{mode}.err').read_text()
    require(log.count('bridge_corrections active')==4, mode)
    require('edges=1253567798' in log and 'exceptions=4460243 bytes=9057579' in log, mode)
    decoder = [int(s)/1e9 for s in re.findall(r'^decode multiple_bgps/151 6443894 (\d+) ',log,re.M)]
    require(len(decoder)==4 and all((v==0)==mode.startswith('ids') for v in decoder), mode)
    times = [int(r['ns'])/1e9 for r in records if r['mode']==mode]
    print(mode, times, 'median s', median(times), 'decoder s', decoder)
    elapsed.append(times)
print('paired wall differences s', [b-a for a,b in zip(*elapsed)])
