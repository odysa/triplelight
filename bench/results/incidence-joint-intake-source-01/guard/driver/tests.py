"""Offline fixtures and a separate optional Darwin process-group rehearsal."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acquire import seal, validate_kit
from audit import analyze, verify_record
from meter import COLUMNS, HEADER, disk, parse_ps, sample_ps, save
from proof import arm, FEED, COARSE, writer_log, BASE, MINIMUM, VERSION, c, digest, evidence, need, parse, programs, small


def reject(call, *args):
    try:
        call(*args)
    except ValueError:
        return
    raise AssertionError("accepted mutation")


def trace(mode, label):
    roles = ["dictionary"] if label == "map" else ["writer","producer"]
    if mode == "pipe":
        roles.append("importer")
    result = HEADER
    for tick in (1,2):
        row = dict.fromkeys(COLUMNS,0)
        row.update(elapsed_ns=tick, free_B=MINIMUM, dictionary_logical_B=c.DICT,
                   image_logical_B=COARSE if label == "build" else 0, metadata_logical_B=692,
                   codes_logical_B=c.CODES if mode == "file" else 0)
        if tick == 1:
            for role in roles:
                row[role + "_rss_B"] = 1024
                row["rss_sum_B"] += 1024
        row["logical_B"] = sum(v for k,v in row.items() if k.endswith("_logical_B"))
        result += "\t".join(map(str,row.values()))+"\n"
    return result


def fixture(folder, mode):
    old = parse(small(HERE / "reference.json"))
    tools = dict(FEED, coarse=digest(b"fixture-only"))
    manifest = "".join(v+"  "+k+"\n" for k,v in tools.items()).encode()
    for pin in FEED.values():
        bad = manifest.replace(pin.encode(), b"0"*64)
        reject(programs, bad, digest(bad))
    (folder / "programs.txt").write_bytes(manifest)
    save(folder / "plan.json", dict(registration=arm(mode,digest(manifest)),mode=mode, version=VERSION, reference=BASE, kit=validate_kit(),
        platform="darwin", minimum_free_B=MINIMUM, initial_free_B=MINIMUM,
        hdt_sha256=c.source["hdt_sha256"], rows=c.N, binary_manifest=digest(manifest),
        programs=programs(manifest,digest(manifest))))
    for name in ("codes.json","producer.stderr","writer.stderr","writer.stdout"):
        (folder / name).write_text((old["dictionary.stderr"] if mode=="pipe" and name=="producer.stderr" else "")+old[name])
    (folder / "writer.stderr").write_bytes(writer_log())
    (folder / "writer.stdout").write_bytes(LEDGER)
    if mode == "file":
        for name in ("dictionary.stdout","dictionary.stderr"):
            (folder / name).write_text(old[name])
    ref = parse(old["construction.json"])
    offset = 1
    for phase in (["map","build"] if mode == "file" else ["build"]):
        phase_info = dict(ref["phases"][phase], begin_ns=offset)
        save(folder / (phase+".json"), phase_info)
        offset += phase_info["elapsed_ns"] + 1
        (folder / (phase+".tsv")).write_text(trace(mode, phase))
    save(folder / "construction.json", dict(wall_ns=ref["wall_ns"]))


def fixture_audit(mode):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        fixture(folder, mode)
        summary = analyze(folder)
        path=folder/"plan.json"
        valid=path.read_bytes()
        bad=parse(valid)
        bad["registration"]=arm("file" if mode=="pipe" else "pipe",bad["binary_manifest"])
        path.write_bytes(c.encode(bad))
        reject(analyze,folder)
        path.write_bytes(valid)
        for key, bad in [("codes.json", b"{}"), ("writer.stdout", b"noise"), ("writer.stdout", b"x"+LEDGER[1:]),
                         ("producer.stderr", b"missing"), ("writer.stderr", b"{}"),
                         ("construction.json", b'{"wall_ns":1}'), ("programs.txt", b"bad"),
                         ("build.tsv", trace("pipe" if mode=="file" else "file","build").encode())]:
            path = folder / key
            original = path.read_bytes()
            path.write_bytes(bad)
            reject(analyze, folder)
            path.write_bytes(original)
        save(folder / "summary.json", summary)
        with contextlib.redirect_stdout(io.StringIO()):
            pin = seal(folder)
        need(summary==verify_record(folder,pin), "fixture replay")
        (folder / "writer.stdout").write_text("stale")
        reject(verify_record,folder,pin)


def units():
    for mode in ("pipe","file"):
        fixture_audit(mode)
    roles = {31:"producer",37:"writer"}
    rows = b"31 1 31 4\n32 31 31 3\n37 1 37 2\n"
    need(parse_ps(rows,roles,True)==dict(producer=4096, importer=3072, writer=2048),"group parse")
    for line in (b"38 1 999 4\n", b"31 1 31 4\n", b"39 33 31 4\n", b"40 31 31 4\n"):
        reject(parse_ps,rows+line,roles,True)
    reject(parse_ps,rows,roles,False)
    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p/".rect-1-2.tmp").write_bytes(b"123")
        (p/"image.coarse").hardlink_to(p/".rect-1-2.tmp")
        (p/"map").mkdir()
        (p/"map/codes.u64le").write_bytes(b"12345678")
        result = disk(p)
        need(result["image_logical_B"]==3 and result["staged_logical_B"]==0 and
             result["codes_logical_B"]==8, "hardlink precedence")
        (p/"alias").symlink_to(p/"image.coarse")
        reject(disk,p)
    print("Two metadata replays, rejection controls, process parser and inode tests passed")


def probe():
    need(sys.platform=="darwin", "Darwin probe")
    # The child and its sole descendant wait on our private input pipe.
    leaf = 'import sys; print("online",flush=True); sys.stdin.read()'
    parent = 'import subprocess,sys; subprocess.run([sys.executable,"-IBS","-c",sys.argv[1]],check=True)'
    def launch(*args):
        return subprocess.Popen([sys.executable,"-IBS","-c",*args], start_new_session=True,
                                stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    with launch(parent, leaf) as p, launch(leaf) as writer:
        try:
            for job in (p, writer):
                need(job.stdout.readline()==b"online\n", "probe startup")
            seen = sample_ps({p.pid:"producer",writer.pid:"writer"},True)
            need(all(seen.get(k,0)>0 for k in ("producer","importer","writer")), "RSS unavailable")
        finally:
            p.stdin.close()
            writer.stdin.close()
        need(p.wait(timeout=5)==writer.wait(timeout=5)==0,"probe exit")
    print("Darwin process group and importer RSS probe passed")


if __name__ == "__main__":
    sys.path.insert(0,str(HERE.parent))
    from project import project
    LEDGER, forecast = project()
    need(parse(small(HERE/"forecast.json")) == forecast,"independent census projection")
    units()
    if sys.argv[1:] == ["--probe"]:
        probe()
