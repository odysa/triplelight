"""Make an isolated input directory for the optional source harness."""
from pathlib import Path
from hashlib import sha256
import sys,json,shutil
root=Path(__file__).resolve().parent
pins=json.loads((root.parent/'original/source.json').read_bytes())
def stage(before,after,dest):
    dest.mkdir()
    (dest/'tmp').mkdir()
    for name in ['reader.rs','count.rs','verify.py']:
        shutil.copyfile(root/name,dest/name)
    for label,source in [('orig',before),('next',after)]:
        files=pins['base'].copy()
        if label=='next':files.update(pins['patched'])
        for path in ['triplelight-core/src/storage.rs','triplelight-exec/src/bgp/mod.rs',
                     'triplelight-exec/src/plan_trace.rs','triplelight-plan/src/representation.rs',
                     'triplelight-plan/src/representation/tests.rs']:
            key='crates/'+path
            data=(source/key).read_bytes()
            if sha256(data).hexdigest()!=files[key]:raise ValueError('unverified source '+key)
            target=dest/label/key
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(data)
if __name__=='__main__':stage(*(Path(p) for p in sys.argv[1:]))
