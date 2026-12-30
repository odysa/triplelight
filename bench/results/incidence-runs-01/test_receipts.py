"""One independent field change per case, outside the package SHA check."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import packet, replay, require


def mutations():
    data = packet()
    edits = [
        ("workers.txt", "diagnostic=false", "diagnostic=true"),
        ("workers.txt", "refusals=1", "refusals=0"),
        ("workers.txt", "refused_bytes=1231743744", "refused_bytes=0"),
        ("workers.txt", "status=memory_limit", "status=ok"),
        ("workers.txt", "order=PSO", "order=POS"),
        ("workers.txt", "visits=13793706", "visits=13793707"),
        ("workers.txt", "query_ns=22664603208", "query_ns=22664603209"),
        ("workers.txt", "ids_ns=22678614958", "ids_ns=22678614959"),
        ("workers.txt", "pass=1", "pass=0"),
        ("workers.txt", "bytes=559996203", "bytes=559996202"),
        ("resources.json", '"exit": 2', '"exit": 0'),
        ("resources.json", '"peak_rss_bytes": 1756774400', '"peak_rss_bytes": 1756774401'),
        ("design.json", '"audit_exit": 1', '"audit_exit": 0'),
        ("audit.json", '"equal": 35', '"equal": 40'),
        ("launch.txt", "185 share unset pair", "185 share finger pair"),
        ("degrees.json", "13690707", "13690708"),
        ("panel.json", "memory_limit", "equal"),
        ("stats.tsv", "roots=13789505", "roots=13789506"),
    ]
    replay(data)
    for name, old, new in edits:
        require(old.encode() in data[name], "mutation missing")
        changed = dict(data)
        changed[name] = data[name].replace(old.encode(), new.encode(), 1)
        try:
            replay(changed)
        except ValueError:
            continue
        raise AssertionError(f"mutation accepted on {name} in {old}")
    print(f"Rejected {len(edits)} mutations of treatment, failure, timing and reference evidence")


if __name__ == "__main__":
    mutations()
