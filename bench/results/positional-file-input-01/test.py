import collections, importlib.util, itertools, os, subprocess, sys, tempfile
from pathlib import Path
spec=importlib.util.spec_from_file_location("acquire",Path(__file__).with_name("acquire.py"))
a=importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

def check():
    cells=a.schedule()
    assert len(cells)==48 and [i['sequence'] for i in cells]==list(range(48))
    for n in [1,2,4]:
        selected=[c for c in cells if c["workers"]==n]
        groups=[[p["arm"] for p in selected if p["block"]==b] for b in range(4)]
        assert all(sorted(row)==list('ABCD') for row in groups)
        assert all(sorted(col)==list('ABCD') for col in zip(*groups))
        assert sorted(pair for row in groups for pair in zip(row,row[1:]))==sorted(itertools.permutations("ABCD",2))
    print('balanced',len(cells))
    a.FLOOR=0
    with tempfile.TemporaryDirectory() as td:
        root=Path(td).resolve()
        fixture=root/'fixture.sh'
        fixture.write_text('#!/bin/sh\nset -eu\nmkdir "$3"\nprintf ok > "$3/spo"\nprintf xyz > part\nsleep 0.15\n')
        fixture.chmod(0o700)
        for cap in [8,0]:
            a.CAP=cap
            dest=root/str(cap)
            dest.mkdir()
            result=a.build(dest,fixture,"/dev/null",subprocess.DEVNULL,2,{"PATH":os.environ["PATH"]})
            assert result["samples"]>0 and result["wall_ns"]>0
            if cap==8:
                assert result["exit"]==0 and result["non_image_B"]==3 and result["workspace_B"]==5
                assert result["rss_B"]>0 and len(result['process_seconds'])==3
            else:
                assert result["stops"]==["timeout"] and result["exit"]!=0
        print("sampler, timeout and clean exit OK")

if __name__=='__main__':
    check()
