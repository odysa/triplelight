"""Record every child separately and preserve the original cumulative RSS gate."""

import os
import resource
import signal
import subprocess
import sys
from study import LIMIT, d


def usage(root):
    files = [p.stat() for p in root.rglob("*") if p.is_file()]
    totals = dict(
        logical=sum(f.st_size for f in files),
        allocated=sum(f.st_blocks * 512 for f in files),
    )
    assert max(totals.values()) < LIMIT, totals
    return totals


def scale():
    if sys.platform == "darwin":
        return 1
    assert sys.platform == "linux", "use a Darwin or Linux host"
    return 1024


def high_water():
    return dict(
        parent=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale(),
        children=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * scale(),
    )


def launch(
    root, stage, args, *, frame=None, output_limit=None, consume=None, immediate=True
):
    """Single-threaded harness, no SIGCHLD handler or other reaper."""
    folder = (root / stage).parent
    base = root / stage
    folder.mkdir(exist_ok=True, parents=True)
    env = dict(os.environ, TMPDIR=str(folder))
    env.pop("TL_STRIDE_FRAME", None)
    if frame is not None:
        env["TL_STRIDE_FRAME"] = str(frame)

    def limits():
        d.limits()
        if output_limit is not None:
            soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
            if soft == resource.RLIM_INFINITY or soft > output_limit:
                resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit, hard))

    err = base.with_suffix(".err")
    sink = None
    with err.open("xb") as stderr:
        try:
            if consume is None:
                sink = base.with_suffix(".stdout").open("xb")
            with subprocess.Popen(
                args,
                env=env,
                cwd=folder,
                preexec_fn=limits,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if consume else sink,
                stderr=stderr,
            ) as child:
                try:
                    value = consume(child.stdout) if consume else None
                except BaseException:
                    try:
                        os.kill(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise
                finally:
                    # wait4 reaps the child. Set the status so Popen.__exit__
                    # cannot perform a second wait for the same process.
                    got, status, rss = os.wait4(child.pid, 0)
                    child.returncode = os.waitstatus_to_exitcode(status)
                    assert got == child.pid
                    raw = dict(
                        stage=stage,
                        exit=child.returncode,
                        direct=rss.ru_maxrss * scale(),
                        **high_water(),
                        workspace=usage(root),
                    )
                    d.save(base.with_suffix(".usage.json"), raw)
        finally:
            if sink is not None:
                sink.close()
    assert child.returncode == 0 and err.stat().st_size == 0, stage
    assert raw["direct"] > 0 and raw["parent"] > 0 and raw["children"] > 0
    if immediate:
        assert raw["parent"] + max(raw["children"], raw["direct"]) < LIMIT, raw
    return value
