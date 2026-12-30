"""Immutable, canonical tables and compressed evidence members."""
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import stat

HOME = Path(__file__).resolve().parent
MANIFEST = "SHA256SUMS"
SEAL = "EVIDENCE.sha256"
MIB = 1 << 20
MAX = 320*MIB
HIST = "d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413"
EXEC = "b8ea8ca936087a8af0074ee98199ffb1b4ada17055171183390aade209c720e5"
EXE_SOURCE = "aa6a4f49e78a73a2f6a7c66345df2850ebba2fa8769b90a1e58542f6a3a95cfe"
ANS = "92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58"
AUDIT = "8012902923883ba85ce43f93417cea773c0718fb2e8ee3a22ab4324fce5c4e15"
SEG = [8004449712,"4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"]
K,N,R,C = 8604,1253567798,825288511,369686747
ARMS = ("full-row","uniform","mixed","local","full-col")
COMPARE = tuple(k for k in ARMS if k!="mixed")
STATS = "frame n rows cols r_single c_single r_max c_max r_sq c_sq".split()
CONTROL = STATS+["answer"]
MOMENTS = STATS+["cursor_bytes"]
COST = "frame edges row_mode col_mode row_only col_only uniform local mixed forced variable corners".split()
FIELDS = ("frame n rows cols answer r_single c_single r_sq c_sq uniform local "
          "r_read c_read implicit duplicates forced_seen forced_base residual defects "
          "r_desc r_data r_fetched c_desc c_data c_fetched row_bytes col_bytes cursor_bytes "
          "margin_ns setup_ns row_ns col_ns finish_ns").split()
CLOCKS = FIELDS[-5:]


def need(ok,why):
    if not ok:
        raise ValueError(why)


def digest(raw):
    return sha256(raw).hexdigest()


def valid(mark):
    need(type(mark) is str and re.fullmatch("[a-f0-9]{64}",mark),"SHA-256 syntax")
    return mark


def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def canonical(raw):
    value = json.loads(raw)
    need(encode(value)==raw,"canonical JSON")
    return value


def pack(data):
    buffer = BytesIO()
    with gzip.GzipFile(fileobj=buffer,filename="",mode="wb",mtime=0,compresslevel=6) as sink:
        sink.write(data)
    return buffer.getvalue()


def unpack(data):
    with gzip.GzipFile(fileobj=BytesIO(data),mode="rb") as source:
        raw = source.read(MAX+1)
    need(len(raw)<=MAX,"expanded member limit")
    return raw


def line(row):
    return ("\t".join(map(str,row))+"\n").encode("ascii")


def table(rows):
    return b"".join(map(line,rows))


def numbers(raw,width):
    need(0<len(raw)<=2048 and raw.endswith(b"\n"),"table framing")
    parts = raw[:-1].split(b"\t")
    need(len(parts)==width and all(x.isdigit() and len(x)<=39 and (x==b"0" or x[0]!=48) for x in parts),
         "unsigned decimal")
    return tuple(map(int,parts))


def rows(raw,schema,count):
    source = BytesIO(raw)
    need(source.readline()==line(schema),"schema "+schema[0])
    for i in range(count):
        values = numbers(source.readline(),len(schema))
        need(values[0]==i,"frame ordinal")
        yield values
    need(not source.read(1),"trailing rows")


def path(root):
    need(root.is_absolute() and root.resolve()==root,"physical absolute path required")
    return root


def stamp(file):
    info = file.lstat()
    need(stat.S_ISREG(info.st_mode) and info.st_size<=MAX,"bounded regular member")
    return info.st_dev,info.st_ino,info.st_size,info.st_ctime_ns,info.st_mtime_ns


def read(file):
    before = stamp(file)
    value = file.read_bytes()
    need(len(value)==before[2] and before==stamp(file),"member changed")
    return value


def write(file,raw):
    with file.open("xb") as stream:
        stream.write(raw)


def manifest(data):
    for name in data:
        need(re.fullmatch("[a-zA-Z0-9_][a-zA-Z0-9_.-]*",name),"flat evidence name")
    return "".join(f"{digest(data[k])}  {k}\n" for k in sorted(data)).encode("ascii")


def authenticated(root,mark,name=MANIFEST):
    body = read(path(root)/name)
    need(digest(body)==valid(mark),"manifest pin")
    data = {f.name:read(f) for f in root.iterdir() if f.name!=name}
    need(manifest(data)==body,"inventory")
    return data


def schedule(stage):
    need(stage in ("trace","time"),"schedule stage")
    arms = ARMS if stage=="trace" else ARMS+ARMS[::-1]
    return [(f"{i:02d}-{arm}",arm) for i,arm in enumerate(arms)]
