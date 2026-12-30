"""Independently join the numeric conversion's receipts and the direct writer."""
from strict import check, direct, packed, parse, read, sha

ROWS = 1_253_567_798
FRAMES = 8_604
BYTES = 4_814_939_928
IMAGE = "61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50"
SEG = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
HDT = "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f"
PSO = "fec93e51161b4925197b1fc9fb0fdc962d551c2173d9a5f443f31b0303f6d74c"
POS = "53032d0a5983df9afad60b3a86b8bd2de8a0ba64379a280f4c32418b226ce29e"
DICT = "6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b"
CODES = "1ab438b4dad0f5e61374244d0406600e02cf546354e4002412197c66afdd5c04"
DICT_B = 3_086_177_252
CODES_B = 2_918_431_112
HDT_B = 13_455_782_866
PLAN = "6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702"
VERIFIED = "279bbc2e6f1fcf223665582d4a007eb7059ea2343b909ff2562e9d7096e3ba0d"
ENCODING = "2bcceac34c8d2b2aab2f5f465c1b3c3bf8e99eb5e2946c78de6fc5ff6f6f960f"
PACK = "dd9e6fc51619d6d13502259d0d70d0575366897d8d50968dbe98717682543001"
STORAGE = "5145814dee6cffbb5c08d379a6c780c7a99944363d7f76dadc7dafe18592108c"
STREAMS = "bfc41992b575ef401823a4e7c6b7734659752faa58f2cdf8f84a3cce1a121405"
ORDERS = "185a915a4728143a355f4b7b4b4a2e791fb67dfe3e4c3b26c74b7a1d229ba6df"
CORE = "d62bab4206cbf2f21fbc457e77f9dd97784c6acf82ea6228f161e9ee2650fa88"
STOCK = "ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b"
RECEIPT = "70f030befe24c035fb6484da4aae32021577a38595cb0b0eac2c35e510cfb180"
FEED = {"hdt-pso":"5d80d569945e3344d3c673eebcd4752a68f83d943f050ab30f406714c352ae47",
        "triplelight-import-hdt":"ad8c1c846c1b79ca2a8e0286b3ba64b78f7b3c211d92f8eb0fff2f691d6933af"}
META = "i p n g source axes hot mode b R hist_max anchors residual frame_max"
ACTUAL = "i p n mode b R hist_bits hist_bytes walk samples main tail actual charged"
DIRECT = "i p n g axes mode b R hist_bits walk samples main tail actual charged"


def table(raw,cols,header):
    names = cols.split()
    lines = raw.decode("ascii").split("\n")
    check(lines.pop()=="" and lines,"empty or incomplete ledger")
    if header:
        check(lines.pop(0)=="\t".join(names),"header")
    for at,line in enumerate(lines):
        row = dict(zip(names,line.split("\t"),strict=True))
        check(row["mode"] in ("F","H","I"),"layout")
        for key,value in row.items():
            if key!="mode":
                check(0<len(value)<=20 and value.isdecimal() and str(int(value))==value,"noncanonical field")
                row[key] = int(value)
        check(row["i"]==at,"frame order")
        yield row


def size(bits):
    return ((bits+63)//64)*8


def join(plan,proof):
    """Project only fields common to the two independent encoder protocols."""
    last = -1
    for p,a in zip(table(plan,META,True),table(proof,ACTUAL,True),strict=True):
        check(all(p[k]==a[k] for k in ("i","p","n","mode","b","R")),"frame identity")
        n,g,b,k,r = (p[x] for x in ("n","g","b","mode","R"))
        check(last<p["p"]<1<<64 and 1<=g<=n and 9<=b<=19 and 64<=r<=4096 and r&(r-1)==0
              and (k=="I" or r==64) and (k!="H" or g>3) and p["hot"]<=n,"frame domain")
        last = p["p"]
        cuts,groups = (n-1)>>b,(g-1)//r
        check(cuts<1024 and (cuts==0)==(a["hist_bits"]==0),"histogram bounds")
        samples = size({"F":0,"H":32*cuts,"I":(b+1)*groups*(cuts+1)}[k])
        main = size(n*{"F":(g-1).bit_length(),"I":b,"H":2}[k])
        tail = size((n-p["hot"])*(g-4).bit_length()) if k=="H" else 0
        hist = size(a["hist_bits"])
        width = 192+p["axes"]+8*groups+samples+hist+main+tail
        check((a["walk"],a["samples"],a["main"],a["tail"],a["hist_bytes"],a["actual"])
              ==(8*groups,samples,main,tail,hist,width),"geometry")
        check(p["anchors"]==8*groups+samples and p["residual"]==main+tail and
              hist<=p["hist_max"] and width-hist==p["frame_max"]-p["hist_max"],"plan price")
        yield {field:(a[field] if field in a else p[field]) for field in DIRECT.split()[:-1]}


def projection(rows):
    base = 32
    triples = frames = 0
    import hashlib
    h = hashlib.sha256()
    for row in rows:
        triples += row["n"]
        frames += 1
        base += 32+row["actual"]
        h.update(packed([row[k] for k in DIRECT.split()[:-1]]))
    return dict(rows=triples,frames=frames,bytes=base,shared=h.hexdigest())


def known(driver):
    root = direct(driver).parent
    prior = root/"prior"
    source = parse(read(prior/"encoded.json",ENCODING))
    check(source==dict(image=IMAGE,pack=PACK,storage=STORAGE),"encoding receipt")
    store = parse(read(prior/"storage.json",STORAGE))
    check(store["bytes"]==BYTES and store["triples"]==ROWS,"packed dimensions")
    ledger = forecast(read(root/"src/plan.tsv",PLAN),read(prior/"pack.tsv",PACK))
    return dict(encoded=ENCODING,archive=IMAGE,ledger=ledger,layout=PLAN)


def approved(folder,policy):
    root = direct(folder)
    receipt = parse(read(root/"verified.json",VERIFIED))
    files = receipt["hashes"]
    check(set(files)=={"registration.json","pack.tsv","storage.json","encoded.json","streams.tsv",
                       "orders.json","audit.err","pack.err"},"authority inventory")
    data = {key:read(root/key,value) for key,value in files.items()}
    check(files["encoded.json"]==ENCODING and not data["audit.err"] and not data["pack.err"] and files["streams.tsv"]==STREAMS
          and files["orders.json"]==ORDERS and files["pack.tsv"]==PACK and files["storage.json"]==STORAGE,
          "authority pin")
    reg = parse(data["registration.json"])
    check(reg["package"]==CORE and reg["plan"]==PLAN and reg["expected"]==dict(
        POS=POS,PSO=PSO,image=SEG,bytes=8004449712,predicates=FRAMES,rows=ROWS),"SEG authority")
    check(parse(data["encoded.json"])==dict(image=IMAGE,pack=PACK,storage=STORAGE)
          and receipt["bytes"]==BYTES and receipt["image_sha256"]==IMAGE
          and receipt["orders"]==parse(data["orders.json"]),"prior output")
    ledger = forecast(read(direct(policy),PLAN),data["pack.tsv"])
    check(receipt["orders"]==dict(PSO=PSO,POS=POS,rows=ROWS,predicates=FRAMES,bytes_per_order=24*ROWS),
          "full order controls")
    return dict(verified=VERIFIED,archive=IMAGE,ledger=ledger,orders=ORDERS,streams=STREAMS)


def charged(row,hist_max):
    n,g = row["n"],row["g"]
    pso = 8*n + 32*((n+63)//64)
    objects = 8*n+4*g+32*((g+63)//64)
    setup = 4*n+20*g
    block = (8*min(n,1<<row["b"])+(128<<10)) if row["mode"]=="I" else 0
    encode = 4*n+16*g+hist_max+row["samples"]+block
    return (32<<20)+max(pso,objects,setup,encode)


def direct_ledger(plan,pack):
    for row,metadata in zip(join(plan,pack),table(plan,META,True),strict=True):
        budget = charged(row,metadata["hist_max"])
        check(budget<=2304<<20,"workspace gate")
        yield row | {"charged":budget}


def transcript(rows):
    return b"".join(("\t".join(str(row[k]) for k in DIRECT.split())+"\n").encode("ascii") for row in rows)

LEDGER = "534937267e5c23ac60c70e774b2810d9e136ed432468caa600c29cd8ca9db7d0"
LAYOUT = "1faf64f8f81ed778d9dcbcc001a91c87fe156c8f521681f65f9f9ac3c3ba629f"
CHARGE = 2_179_005_800


def forecast(plan,pack):
    rows = list(direct_ledger(plan,pack))
    ledger = transcript(rows)
    check(len(ledger)==647912 and sha(ledger)==LEDGER and projection(rows)==dict(
           rows=ROWS,frames=FRAMES,bytes=BYTES,shared=LAYOUT)
          and max(r["charged"] for r in rows)==CHARGE,"independent writer projection")
    return LEDGER
