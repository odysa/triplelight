"""Two optional Linux process observations outside the timed query loop."""
from pathlib import Path
import sys

# Anonymous RSS helps expose resident heap retained across queries. It
# cannot distinguish table allocations from allocator or query leftovers.
STATUS = {"VmRSS":"rss","RssAnon":"anon","RssFile":"file","VmHWM":"hwm"}
IO = {"read_bytes":"io_read","rchar":"rchar"}
NAMES = tuple((*STATUS.values(),*IO.values()))
USAGE = tuple(f"{phase}_{name}_bytes" for phase in ("ready","last") for name in NAMES)


def extract(raw,keys,unit):
    result = {}
    for line in raw.splitlines():
        key,_,value = line.partition(b":")
        name = keys.get(key.decode("ascii","replace"))
        if name is None:
            continue
        fields = value.split()
        if not fields or fields[1:]!=unit or not fields[0].isdigit() or len(fields[0])>20:
            continue
        result[name] = int(fields[0])*(1024 if unit else 1)
    return result


def observe(rec,phase):
    # Do not delay a missing /proc, collect process identifiers in the
    # release, or replace unavailable observations with zeroes.
    if sys.platform!="linux" or type(rec.get("pid")) is not int or rec["pid"]<=0:
        return
    root = Path("/proc")/str(rec["pid"])
    for name,keys,unit in (("status",STATUS,[b"kB"]),("io",IO,[])):
        try:
            values = extract((root/name).read_bytes(),keys,unit)
        except OSError:
            continue
        for k,n in values.items():
            rec[f"{phase}_{k}_bytes"] = n
