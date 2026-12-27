"""Adversarial checks of the offline comparison. Changes are in-memory only."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixture import HERE,actual,answers,check,loads,read,schedule
from verify import payload,wire

def body(f,name,role='candidate'):
    plan,jobs=schedule(f)
    slot=next(c['slot'] for c in plan['calls'] if c['role']==role and
              ((name=='inventory' and c['kind']=='inventory-disk') or
               (c['kind']=='query' and c['case']['name']==name)))
    rec=read(HERE/f/'receipt.json')['native'][f'{slot:03}']
    return jobs[rec['query']],loads(payload(rec['body']))

def change(name,label,edit,should_match=False):
    w,doc=body('inverted',name)
    expected=answers('inverted',w)
    check(actual(wire(doc),w)==expected,'initial control')
    rows=doc['results']['bindings']
    edit(rows,doc['head'])
    try:
        same=actual(wire(doc),w)==expected
    except (TypeError,ValueError,KeyError):
        same=False
    check(same==should_match,label)
    print(label,'retained' if same else 'detected')

def stale(old,new):
    def edit(rows,head):
        key=next(r for r in rows if r['s']['value']==f'urn:s:{new:05}')
        key['s']['value']=f'urn:s:{old:05}'
    return edit

def main():
    change('ids','unchanged count, stale stride membership',stale(160,159))
    change('general65-ids','unchanged count, stale short membership',stale(159,193))
    change('small32','old small32 count',lambda r,h:r[0]['n'].update(value='16'))
    change('small','old small count',lambda r,h:r[0]['n'].update(value='64'))
    change('small31','numeric spelling',lambda r,h:r[0]['n'].update(value='016'))
    change('small31','wrong subtype',lambda r,h:r[0]['n'].update(datatype='http://www.w3.org/2001/XMLSchema#long'))
    change('small31','missing datatype',lambda r,h:r[0]['n'].pop('datatype'))
    change('ids','unordered reversal',lambda r,h:r.reverse(),True)
    change('ids','one duplicate replaces one missing subject',lambda r,h:r.__setitem__(0,r[-1]))
    change('ids','unbound subject',lambda r,h:r[0].clear())
    change('inventory','inventory reversal',lambda r,h:r.reverse())
    change('inventory','reordered projection',lambda r,h:h['vars'].reverse())
    try:loads('{"n":1,"n":2}')
    except ValueError:print('duplicate JSON key detected')
    else:raise ValueError('duplicate JSON key accepted')

if __name__=='__main__':main()
