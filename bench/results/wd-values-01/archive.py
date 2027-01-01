"""Check all recorded runs and print the two matched pairs of process medians."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import sys
import contextlib
from check import oracle, report, need


def verify(sample=None):
    root = Path(__file__).parent
    with TemporaryDirectory() as tmp, ZipFile(root / "raw.zip") as archive:
        archive.extractall(tmp)
        data = Path(tmp)
        answers = {int(k): v for k, v in json.loads((data / "answers.json").read_text()).items()}
        if sample:
            need(answers == oracle(Path(sample)))
        for i in range(1, 6):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                print(answers)
                report(answers, data / f"run{i}")
            need(out.getvalue() == (data / f"result{i}").read_text())
            print(f"run {i}", out.getvalue(), sep="\n")


if __name__ == "__main__":
    verify(*sys.argv[1:])
