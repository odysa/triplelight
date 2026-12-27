"""Generate the registered local RDF data and independently check SPARQL answer bags."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json,re
HERE=Path(__file__).resolve().parent
GRAPH={'original':'1ba7c91a6c9084cb31e5c6337b1455edf622a2f30ae40f8fae5b8120eb55f692',
       'inverted':'f46225afa76227091e9bff5d1308c51007be3b27441fcf8addd9635fdb6f88d4'}
PLAN={'original':'b7e1bdcc2662e804a08dcc190946452b37e5e6bf09cbf88ce5a9bf3b0eb176c5',
      'inverted':'69f8f7ee42ee7b8f75dd6e72c7531204ca91fbd8adee5d0e69ba3e0da9e38bbb'}
INDEX={'original':'c9053a459746625dfd47ac5d072b0eb83736077009992a80edbe6b365125833b',
       'inverted':'0fde9289f1a0ceb7f1f41c36985f8f7e634440920bd42da6515da93afb38e409'}
JARS='c24c8c2b1d9627b2d57eacb44c11cac6a0288f23a128ff630077a632d2afff01'
JDK='c44bb5e63341a3210c998cc953f25546f8474fa7d83044965af84889d4594159'
INV='SELECT ?s ?p ?o WHERE { ?s ?p ?o } ORDER BY ?p ?s ?o'
COUNT='(COUNT(*) AS ?n)'
INTEGER='http://www.w3.org/2001/XMLSchema#integer'
def check(cond,msg):
    if not cond:raise ValueError(msg)
def sha(b):return sha256(b).hexdigest()
def digest(p):
    h=sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(65536),b''):h.update(b)
    return h.hexdigest()
def unique(pairs):
    d=dict(pairs)
    check(len(d)==len(pairs),'duplicate JSON property')
    return d
def loads(raw):return json.loads(raw,object_pairs_hook=unique)
def read(p):return loads(p.read_bytes())
def dump(x):return json.dumps(x,sort_keys=True,indent=2)+'\n'
def members(f,p):
    if p<9:v=range(p*64,1024+p*65)
    elif p==9:v=range(1544,2312)
    elif p==10:v=range(0,1024,2)
    elif p==11:v=range(0,1539,3)
    elif p==12:v=range(511)
    elif 13<=p<=16:v=range(128,[192,193,160,159][p-13])
    else:v=()
    if f=='inverted' and p in (10,14):
        old,new={10:(160,159),14:(159,193)}[p]
        v=sorted((set(v)-{old})|{new})
    return set(v)
def graph(f):
    rows=''.join(f'<urn:s:{s:05}> <urn:p:{p:02}> <urn:o> .\n' for p in range(17) for s in sorted(members(f,p)))
    b=rows.encode('ascii')
    check(sha(b)==GRAPH[f] and len(rows.splitlines())==11748,'graph')
    return b
def parse_query(w):
    if w==INV:return 'inventory',()
    m=re.fullmatch(r'SELECT (\?s|\(COUNT\(\*\) AS \?n\)) WHERE \{ ((?:\?s <urn:p:\d\d> <urn:o> \. ){2,9})\}',w)
    check(m is not None,'unexpected query form')
    return ('ids' if m[1]=='?s' else 'count'),tuple(map(int,re.findall(r'urn:p:(\d\d)',m[2])))
def schedule(f):
    path=HERE/f/'plan.json'
    check(digest(path)==PLAN[f],'plan hash')
    plan=read(path)
    check(plan['fixture']==GRAPH[f],'graph binding')
    orig=f=='original'
    check(len(plan['calls'])==(207 if orig else 43),'slot count')
    texts=[]
    for i,c in enumerate(plan['calls']):
        check(c['slot']==i,'slot index')
        if c['argv'][0]!='query':continue
        w=c['argv'][2]
        kind,arms=parse_query(w)
        if kind=='inventory':check(c['case'] is None,'inventory scope')
        else:check(c['case']['arms']==list(arms) and c['case']['output']==kind,'query shape')
        if w not in texts:texts.append(w)
    check(len(texts)==(18 if orig else 9) and texts[0]==INV,'distinct queries')
    jobs={f'q{i:02}':w for i,w in enumerate(texts)}
    for i,w in enumerate(texts[1:],1):
        other='?s' if parse_query(w)[0]=='count' else COUNT
        alt='SELECT '+other+' WHERE '+w.split(' WHERE ',1)[1]
        if alt not in jobs.values():jobs[f'x{i:02}']=alt
    check(len(jobs)==(35 if orig else 15),'supplementary queries')
    return plan,jobs
def wires(jobs):return ''.join(f'{q}\t{w}\n' for q,w in jobs.items()).encode('ascii')
def answers(f,w):
    kind,arms=parse_query(w)
    iri=lambda v:('uri','',v)
    subject=lambda s:iri(f'urn:s:{s:05}')
    if kind=='inventory':
        return (('s','p','o'),tuple((subject(s),iri(f'urn:p:{p:02}'),iri('urn:o'))
             for p in range(17) for s in sorted(members(f,p))))
    ids=sorted(set.intersection(*(members(f,p) for p in arms)))
    if kind=='ids':return (('s',),tuple((subject(s),) for s in ids))
    return (('n',),((('literal',INTEGER,str(len(ids))),),))
def actual(raw,w):
    doc=loads(raw)
    check(set(doc)=={'head','results'} and set(doc['head'])=={'vars'} and
          set(doc['results'])=={'bindings'},'SPARQL JSON schema')
    cols=doc['head']['vars']
    check(isinstance(cols,list) and len(cols)==len(set(cols)),'columns')
    bindings=doc['results']['bindings']
    check(isinstance(bindings,list),'bindings')
    def term(v):
        check(isinstance(v,dict) and type(v.get('value')) is str,'term')
        if v.get('type')=='uri':check(set(v)=={'type','value'},'uri')
        else:check(set(v)=={'type','datatype','value'} and v.get('type')=='literal'
                   and v.get('datatype')==INTEGER,'integer literal')
        return (v['type'],v.get('datatype',''),v['value'])
    rows=[]
    for r in bindings:
        check(set(r)==set(cols),'unbound or unexpected columns')
        rows.append(tuple(term(r[k]) for k in cols))
    return tuple(cols),tuple(rows if w==INV else sorted(rows))
