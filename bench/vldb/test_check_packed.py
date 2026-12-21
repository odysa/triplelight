"""Independent encoder for a single fence page. No native storage code."""
from hashlib import sha256
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import check_packed as cp
else:
    import check_packed as cp


def bits(values, width):
    return sum(v << (i * width) for i, v in enumerate(values)).to_bytes((len(values)*width+7)//8, "little")


def pair(magic):
    projected = magic.startswith(b"RDFPOS")
    n = 32
    header = cp.HEADER.pack(magic, n*256, 256)
    compact = cp.HEADER.pack(cp.PACKED[magic], n*256, 256)
    ordinals = list(range(n))
    if projected:
        ordinals.reverse()
    records = bytearray()
    payload = bytearray()
    checks = bytearray()
    for i in ordinals:
        block = struct.pack("<QQQBBB", i+1, 2, 1, 0, 0, 8) + bytes(range(256))
        payload.extend(block)
        # Opaque CRC bytes. Identity of the CRC field is checked here.
        checks.extend(struct.pack("<I", i))
        records.extend(cp.FENCE.pack(i+1, 2, 256, i, len(block), i if projected else 0))
    width = len(block).bit_length()
    page = cp.PAGE.pack(len(block), 1, 2, 256, 1, width, 5, 0, 0, 5 if projected else 0)
    page += bits([0] + [len(block)]*(n-1), width) + bits(ordinals, 5)
    if projected:
        page += bits(ordinals, 5)
    packed = struct.pack("<H", len(page)) + page + checks
    packed += struct.pack("<Q", len(packed)+8)
    return (header + payload + records + sha256(header+records).digest(),
            compact + payload + packed + sha256(compact+packed).digest(), len(header)+len(payload))


def dictionary(tag, block, kind=1):
    payload = bytes([tag]) + block
    magic = b"RDFDID04"
    key = ((kind << 60) + 1).to_bytes(8, "big")
    last = b"<urn:x>"
    rows = struct.pack("<IQII", 1, 8, len(payload), 8) + key + struct.pack("<I", len(last)) + last
    rows += sha256(payload).digest()
    return magic + payload + rows + struct.pack("<Q", len(rows)) + sha256(magic+rows).digest()


class PackedReceipts(unittest.TestCase):
    def test_offsets_and_disordered_slots(self):
        for magic in cp.PACKED:
            left, right, start = pair(magic)
            self.assertEqual(cp.audit_index(left, right, True)["frames"], 32)
            self.assertEqual(cp.audit_index(left, left, False)["frames"], 32)
            with self.assertRaises(ValueError):
                cp.audit_index(left, right, False)
            for offset in [24, start, start+2, start+34, start+47, -41, -40]:
                modified = bytearray(right)
                modified[offset] ^= 1
                # Reseal the directory to isolate the identity and semantic checks.
                modified[-32:] = sha256(modified[:24]+modified[start:-32]).digest()
                with self.assertRaises((ValueError, struct.error)):
                    cp.audit_index(left, modified, True)

    def test_dictionary_identity(self):
        left = dictionary(0, b"\x01\x00" + b"a"*200)
        self.assertEqual(cp.audit_terms(left, left, False)["blocks"], 1)
        for alternate in [dictionary(0, b"\x01\x00" + b"b"*200), dictionary(0, b"\x01\x00" + b"a"*200, 2), left[:-1]]:
            with self.assertRaises(ValueError):
                cp.audit_terms(left, alternate, True)

    def test_payload_identity_after_iri_compression(self):
        left = dictionary(0, b"\x01\x00" + b"a"*200)
        # zstd frames for one little-endian count and 200 or 201 'a' bytes.
        exact = bytes.fromhex("28b52ffd20ca550000180100610100440a0c01")
        changed = bytes.fromhex("28b52ffd20cb550000180100610100450a0c01")
        packed = dictionary(1, exact)
        audit = cp.audit_terms(left, packed, True)
        self.assertEqual(audit["iri_changes"], 1)
        self.assertEqual(audit["terms"], 1)
        self.assertEqual(audit["saved_bytes"], len(left) - len(packed))
        self.assertEqual(audit["lean_sha256"], cp.audit_terms(left, left, False)["lean_sha256"])
        with self.assertRaises(ValueError):
            cp.audit_terms(left, packed, False)
        for frame in [changed, exact + b"extra", exact[:-1]]:
            with self.assertRaises(ValueError):
                cp.audit_terms(left, dictionary(1, frame), True)
        with self.assertRaises(ValueError):
            cp.audit_terms(dictionary(0, b"\x01\x00" + b"a"*200, 3), dictionary(1, exact, 3), True)
        with TemporaryDirectory() as a, TemporaryDirectory() as b:
            (Path(a)/"dictionary.unified").write_bytes(left)
            (Path(b)/"dictionary.unified").write_bytes(packed)
            self.assertEqual(cp.compare_iri(Path(a), Path(b)), audit)


if __name__ == "__main__":
    unittest.main()
