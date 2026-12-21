"""Read pinned ZIP ranges from the official YAGO 4.5.0.2 distribution."""
from hashlib import sha256
import struct
from urllib.request import Request, urlopen
import zlib

URL = "https://yago-knowledge.org/data/yago4.5/yago-4.5.0.2.zip"
SCOPE = "https://yago-knowledge.org/downloads/yago-4-5"
LICENSE = "https://creativecommons.org/licenses/by-sa/3.0/"
PAPER = "https://doi.org/10.1145/3626772.3657876"
SIZE = 12_362_922_810
RANGES = {
    "sample": (0, 12_582_911, "5b5072a684b8df1d1d0996de4d3e9fe007344eef2af8237617825c50bcf22a1c"),
    "last": (12_360_796_505, SIZE - 1, "4f2bbdac964263d324e0c9245866b6f99bf94cc471f27b322183224445606d28"),
}
MEMBERS = {
    "schema": ("sample", 0, 36_440, 0x5fee1dff,
               "9f1a9290d7cae5610c145bdb1c73928afb3d598e06604ced5a1b612bd704ee93"),
    "taxonomy": ("last", 0, 13_351_675, 0x28b2b209,
                 "a2090f018039c63e2290c59484b73a322fe8287ab2f8a0f394b211e69209c126"),
    "facts": ("sample", 5_940, 99_521_735, None,
              "d1bcd7a497493a2369ba89ec7ed924e3dc5fdff61ef9a4dd4e26618396d78d79"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def provenance():
    return dict(source=URL, provenance=SCOPE, paper=PAPER, license=LICENSE,
                creator="YAGO team, Télécom Paris", archive_bytes=SIZE,
                ranges={name: dict(start=start, end_inclusive=end, sha256=pin)
                        for name, (start, end, pin) in RANGES.items()},
                turtle={name: dict(member="yago-" + name + ".ttl", offset=RANGES[part][0] + offset,
                                   complete=crc is not None, crc32=crc, bytes=n, sha256=pin)
                        for name, (part, offset, n, crc, pin) in MEMBERS.items()})


def read_range(directory, name, fetch):
    start, end, pin = RANGES[name]
    count = end + 1 - start
    path = directory / ("yago-4.5.0.2." + name)
    if path.exists():
        require(path.stat().st_size == count, "wrong local byte range")
        raw = path.read_bytes()
    else:
        require(fetch, "missing YAGO input, use --fetch")
        request = Request(URL, headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
        with urlopen(request, timeout=90) as response:
            require(response.status == 206 and response.headers["Content-Range"] == f"bytes {start}-{end}/{SIZE}",
                    "server did not return the exact byte range")
            raw = response.read(count + 1)
    require(len(raw) == count and sha256(raw).hexdigest() == pin, "wrong source bytes")
    if not path.exists():
        with path.open("xb") as output:
            output.write(raw)
    return raw


def turtle(raw, name):
    """Pinned unencrypted deflate members. Stop before the partial facts line."""
    _, offset, n, crc, pin = MEMBERS[name]
    signature, _, flags, codec = struct.unpack_from("<4sHHH", raw, offset)
    require(signature == b"PK\x03\x04" and codec == 8 and not flags & 1, "unexpected ZIP member")
    length, extra = struct.unpack_from("<HH", raw, offset + 26)
    start = offset + 30
    require(raw[start:start + length] == ("yago-" + name + ".ttl").encode(), "unexpected ZIP name")
    decoder = zlib.decompressobj(-15)
    result = decoder.decompress(raw[start + length + extra:], n + 65_536)
    require(not decoder.unconsumed_tail, "excessive decoded payload")
    if crc is not None:
        require(decoder.eof and zlib.crc32(result) == crc, "wrong complete member CRC")
    else:
        require(not decoder.eof, "unexpected facts boundary")
        result = result[:result.rfind(b"\n") + 1]
    require(len(result) == n and sha256(result).hexdigest() == pin, "wrong decoded bytes")
    return result
