"""One local source-mode JVM per call. Input jars, JDK and dataset are never fetched."""
import os,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixture import HERE,JARS,JDK,digest,check,read,dump,graph,schedule,wires,actual,answers
def run(f,dest):
    os.umask(0o077)
    java=Path(os.environ['JAVA_BIN']).resolve(strict=True)
    cp=Path(os.environ['JENA_CP_FILE']).read_text().strip()
    jars=[Path(j) for j in cp.split(os.pathsep)]
    check(len(jars)==39 and all(j.is_absolute() and j.is_file() for j in jars),'local classpath')
    check(digest(java)==JDK and digest(HERE/'jars.json')==JARS,'Java and jar pins')
    check([[j.name,digest(j)] for j in jars]==read(HERE/'jars.json'),'ordered jar fingerprints')
    _,jobs=schedule(f)
    dest.mkdir()
    private=dest/'private'
    private.mkdir()
    inputs=dest/'inputs'
    inputs.mkdir()
    (inputs/'graph.nt').write_bytes(graph(f))
    (inputs/'queries.tsv').write_bytes(wires(jobs))
    env={'PATH':'/usr/bin:/bin','LC_ALL':'C','LANG':'C','TZ':'UTC','HOME':str(private),'TMPDIR':str(private)}
    flags=['-XX:ActiveProcessorCount=1','-XX:+UseSerialGC','-Xint','-Xmx144m','-XX:MaxMetaspaceSize=80m',
           '-XX:ReservedCodeCacheSize=12m','-XX:-UsePerfData','-Dfile.encoding=UTF-8','-Duser.timezone=UTC']
    pins={p:digest(HERE/p) for p in ('ReprJena.java','run_arq.py','fixture.py')}
    pins.update(java=JDK,jars=JARS,flags=flags,inputs={p.name:digest(p) for p in inputs.iterdir()})
    (dest/'pins.json').write_text(dump(pins))
    argv=[str(java),*flags,'-Duser.home='+str(private),'-Djava.io.tmpdir='+str(private),
          '-cp',cp,'--source','21',str(HERE/'ReprJena.java'),str(inputs),str(dest/'results')]
    rc='incomplete'
    try:
        with (dest/'out').open('xb') as out,(dest/'err').open('xb') as err:
            rc=subprocess.run(argv,cwd=private,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,timeout=180).returncode
    finally:
        (dest/'code').write_text(str(rc)+'\n')
    check(rc==0,'JVM failed, preserve the run')
    failed=[]
    for n,w in jobs.items():
        got=actual((dest/'results'/(n+'.json')).read_bytes(),w)
        if got!=answers(f,w):failed.append(n)
    print(f,len(jobs),'queries, discrepancies',failed)
    return int(bool(failed))
if __name__=='__main__':raise SystemExit(run(sys.argv[1],Path(sys.argv[2]).resolve()))
