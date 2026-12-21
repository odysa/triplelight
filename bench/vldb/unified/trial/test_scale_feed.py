"""Exercise both physical column orders without access to a native base."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from questions import SPO
from resources import identity
import scale_feed as feed
import scale_policy as p


class Feeds(TestCase):
    def test_streams_only_spo_retains_rows(self):
        with TemporaryDirectory() as base:
            root = Path(base)
            source = root / "store"
            source.mkdir()
            for k in feed.STORE:
                (source / k).write_text(k)
            frozen = {k: identity(source / k)["sha256"] for k in feed.STORE}
            rows = b"".join(SPO.pack(i, 10, i + 1) for i in range(5))
            chosen = rows[24:48] + rows[72:96]
            (root / "sample").write_bytes(chosen)
            for k in ("reference-scans", "relation-trial"):
                (root / k).touch()
            pipe = root / "production-feed"
            census = root / "census"
            sample = json.dumps(identity(root / "sample")["sha256"])
            pipe.write_text(f"""#!/bin/bash
set -eu
if [[ "$1" == spo ]];then
    test "$#" = 4
    test "$3" = 2
    cp "$(dirname "$0")/sample" "$4"
    n=2
    signature='{sample}'
else
    test "$#" = 2
    n=0
    signature=null
fi
echo "$1"
echo '{{"schema":"native-feed-v1","order":"'"$1"'","encoding":"u64le[3]","rows":5,"sample":'"$n"',"sample_sha256":'"$signature"',"sha256":"{"a" * 64}"}}' >&2
""")
            census.write_text("""#!/bin/bash
set -eu
read order
test "$order" = "$1"
test "$2" = -
if [[ "$order" == spo ]];then
    test "$#" = 3
    test "$3" = 65536
    echo "rows=5 source=5 cap=65536"
else
    test "$#" = 2
    echo "rows=5 source=5 predicates=4"
fi
""")
            for tool in (pipe, census):
                tool.chmod(0o700)
            with (
                patch.object(feed, "STORE", frozen),
                patch.object(p, "SAMPLE", 2),
                patch.object(p, "SOURCE_ROWS", 5),
                patch.object(p, "boot", return_value="fixture"),
                patch("platform.system", return_value="Linux"),
                patch("platform.machine", return_value="x86_64"),
                patch("resource.getpagesize", return_value=4096),
                patch("shutil.disk_usage") as disk,
            ):
                disk.return_value.free = 20 << 30
                feed.save(root / "design.json", p.design())
                feed.capture(root, root, source)
                self.assertEqual(chosen, (root / "source/rows.bin").read_bytes())
                self.assertEqual(feed.inspect(root), p.read(root / "feeds.json"))
                log = root / "feed/pos/stdout"
                log.write_text("rows=5 source=4 predicates=4")
                with self.assertRaisesRegex(ValueError, "census count"):
                    feed.inspect(root)
