"""Rotate positions across independent, empty application caches."""

import subprocess
import sys

for direction in ("forward", "reverse"):
    for i in range(2):
        subprocess.run(
            [
                sys.executable,
                "-B",
                "once.py",
                direction + str(i),
                "both-4096,either-4096",
                "1",
            ],
            check=True,
        )
