"""Stage a known validated SEG reader and the native prototype in a fresh build tree."""

import hashlib
import shutil
import sys
from pathlib import Path

if not __debug__ or len(sys.argv) != 3:
    raise SystemExit("use prepare.py CENSUS_PUBLIC FRESH_SOURCE_DIR")
public, out = map(Path, sys.argv[1:])
source = public / "src/base.rs"
assert source.stat().st_size < 30_000
assert (
    hashlib.sha256(source.read_bytes()).hexdigest()
    == "0f18ed3f1366a008c9f58eaa20052e3e1fbbdf188c02b9d7cd4d8b43e4784bac"
)
text = source.read_text()
assert (
    text.count("pub(crate) mod whole;")
    == text.count("whole::HELD")
    == text.count("#[cfg(test)]")
    == 1
)
text = text.split("// Low-cardinality test oracle")[0]
text = text.replace("pub(crate) mod whole;", "").replace("whole::HELD", "crate::FOOTER")
shutil.copytree(Path(__file__).resolve().parent / "native", out)
(out / "base.rs").write_text(text + '\ninclude!("axes.rs");\n')
