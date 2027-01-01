"""Convert pinned single-pattern requests to a private reference specification."""

from pathlib import Path
import re
import sys


def main(source):
    rows = {}
    for line in source.read_text().splitlines():
        key, query = line.split("\t", 1)
        if key == "paths/446":
            path = re.fullmatch(
                r"SELECT \* WHERE \{\s*\?x1\s+\(<[^>]+>\)\*\s+<([^>]+)>\s*\.?\s*\}",
                query,
            )
            if not path:
                raise ValueError(key)
            endpoint = path.group(1)
        if not key.startswith("single_bgps/"):
            continue
        n = int(key.split("/")[1])
        atom = r"(<[^>\s]+>|\?x\d+)"
        m = re.fullmatch(
            r"SELECT \* WHERE \{\s*" + r"\s+".join([atom] * 3) + r"\s*\.?\s*\}", query
        )
        if not m:
            raise ValueError(key)
        parts = m.groups()
        if n in rows or parts[1] in (parts[0], parts[2]) and parts[1].startswith("?"):
            raise ValueError(n)
        rows[n] = parts
    if sorted(rows) != list(range(1, 281)):
        raise ValueError("roster")
    print(endpoint)
    for n in sorted(rows):
        print(n, *rows[n])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
