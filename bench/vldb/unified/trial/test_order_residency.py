"""Bound cache-observer mappings independently of the full image length."""

import errno
import mmap
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    import layout_trials as layout


class Residency(unittest.TestCase):
    def test_partial_tail_and_no_overlapping_windows(self):
        page = mmap.PAGESIZE
        window = 16384 * page
        views = []
        make = mmap.mmap

        def observe(fd, length, *, access, offset):
            self.assertTrue(all(v.closed for v in views))
            self.assertEqual(offset, window * len(views))
            self.assertEqual(access, mmap.ACCESS_COPY)
            self.assertIn(length, (window, page + 1))
            views.append(make(fd, length, access=access, offset=offset))
            return views[-1]

        def prices(address, size, bits):
            self.assertEqual(len(views[-1]), size)
            self.assertEqual(address % page, 0)
            self.assertEqual(len(bits), (size + page - 1) // page)
            bits[0], bits[-1] = 3, 1
            if len(bits) > 2:
                bits[1] = 2
            return 0

        with (
            tempfile.TemporaryFile() as raw,
            patch.object(layout.ctypes, "CDLL") as shared,
            patch.object(mmap, "mmap", observe),
        ):
            shared.return_value.mincore = prices
            self.assertEqual(layout.resident_pages(raw.fileno()), 0)
            raw.truncate(2 * window + page + 1)
            self.assertEqual(layout.resident_pages(raw.fileno()), 6)
            self.assertEqual(len(views), 3)
            self.assertTrue(all(v.closed for v in views))

    def test_abort_on_failed_page_query(self):
        with (
            tempfile.TemporaryFile() as f,
            patch.object(layout.ctypes, "CDLL") as lib,
            patch.object(layout.ctypes, "get_errno", return_value=errno.ENOMEM),
        ):
            f.truncate(1)
            lib.return_value.mincore.return_value = -1
            with self.assertRaises(OSError) as error:
                layout.resident_pages(f.fileno())
            self.assertEqual(error.exception.errno, errno.ENOMEM)

    @unittest.skipUnless(sys.platform == "linux", "Linux address-space limits")
    def test_image_larger_than_observer_limit(self):
        code = """
import mmap
import resource
import tempfile
from layout_trials import resident_pages
cap = 192 << 20
resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
with tempfile.TemporaryFile() as f:
    length = (256 << 20) + 1
    f.truncate(length)
    count = resident_pages(f.fileno())
    if not 0 <= count <= length // mmap.PAGESIZE + 1:
        raise ValueError(count)
"""
        subprocess.run([sys.executable, "-B", "-c", code], check=True, cwd=ROOT)
