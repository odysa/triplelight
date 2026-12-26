"""Generate one study graph in a fresh directory, using only local inputs."""
from pathlib import Path
import re
import subprocess
import tarfile
import zipfile

from inputs import FIXTURES, SUITES, sha

JAVA = ["java", "-XX:ActiveProcessorCount=4"]
ONTOLOGY = "http://swat.cse.lehigh.edu/onto/univ-bench.owl"


def check_hash(path, expected):
    actual = sha(path)
    if actual != expected:
        raise ValueError(f"{path.name} sha256 {actual}, expected {expected}")


def unpack(name, manifest, archives, work):
    archive = archives / name
    check_hash(archive, manifest["archives"][name]["sha256"])
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as src:
            src.extractall(work)
    else:
        with tarfile.open(archive) as src:
            src.extractall(work, filter="data")


def bsbm(work, output, products):
    # Same classpath and arguments as bsbmtools-0.2/generate. Its calendar
    # arithmetic uses the JVM's local timezone, including DST transitions.
    subprocess.run([*JAVA, "-Duser.timezone=America/New_York", "-Dfile.encoding=UTF-8",
                    "-Xmx256M", "-cp", ".:lib/*", "benchmark.generator.Generator",
                    "-fc", "-pc", str(products), "-s", "nt", "-fn", output.stem,
                    "-dir", "td_data-" + output.stem], cwd=work, check=True)
    (work / output.name).rename(output)


def lubm(work, output, spec, cp):
    # UBA concatenates a literal backslash even on POSIX. Limit its prefix
    # to "u", then pass numeric university/department order to RIOT.
    subprocess.run([*JAVA, "-Duser.dir=u", "-cp", work / "classes",
                    "edu.lehigh.swat.bench.uba.Generator", "-univ", str(spec["universities"]),
                    "-index", "0", "-seed", "0", "-onto", ONTOLOGY],
                   cwd=work, stdout=subprocess.DEVNULL, check=True)
    files = {}
    for path in work.iterdir():
        match = re.fullmatch(r"u\\University(\d+)_(\d+)\.owl", path.name)
        if match:
            name = path.name[2:]
            path.rename(work / name)
            files[tuple(map(int, match.groups()))] = name
    if len(files) != spec["owl_files"]:
        raise ValueError(f"UBA wrote {len(files)} OWL files, expected {spec['owl_files']}")
    names = [files[k] for k in sorted(files)]
    # rdf:about="" in each ontology header resolves to the local filename.
    header = re.compile(rb"^<file:[^>]+/(University\d+_\d+\.owl)>")
    with output.open("xb") as out:
        for start in range(0, len(names), 500):
            cmd = [*JAVA, "-Xmx3g", "-cp", cp, "riotcmd.riot", "--output=ntriples",
                   *names[start:start + 500]]
            with subprocess.Popen(cmd, cwd=work, stdout=subprocess.PIPE) as riot:
                for line in riot.stdout:
                    if line.startswith(b"<file:"):
                        line = header.sub(rb"<file:///lubm/\1>", line)
                    out.write(line)
                if riot.wait():
                    raise RuntimeError(f"RIOT failed at {names[start]}")


def freeze_watdiv(model, seed, date):
    # The upstream model also defaults an unbounded date to the local day.
    for before, after, count in [
        ("static_cast<unsigned> (time(0))", f"static_cast<unsigned> ({seed})", 1),
        ("srand (time(NULL))", f"srand ({seed})", 1),
        ("boost::gregorian::to_iso_extended_string(cur_date)", f'string("{date}")', 2),
    ]:
        if model.count(before) != count:
            raise ValueError(f"unexpected WatDiv model.cpp pattern: {before}")
        model = model.replace(before, after)
    return model


def watdiv(work, output, scale, config, boost):
    check_hash(Path("/usr/share/dict/words"), config["words_sha256"])
    model = work / "src/model.cpp"
    model.write_text(freeze_watdiv(model.read_text(), config["seed"], config["date"]))
    dest = work / "bin/Release"
    dest.mkdir(parents=True, exist_ok=True)
    includes = ["-I", boost.resolve()] if boost else []
    subprocess.run(["clang++", "-std=c++14", "-O2", "-w", "-Iinclude", *includes,
                    "src/dictionary.cpp", "src/model.cpp", "src/statistics.cpp",
                    "src/volatility_gen.cpp", "-o", dest / "watdiv"], cwd=work, check=True)
    with output.open("xb") as out:
        subprocess.run(["./watdiv", "-d", "../../model/wsdbm-data-model.txt", str(scale)],
                       cwd=dest, stdout=out, check=True)
    check_hash(dest / "saved.txt", config["saved_sha256"])


def generate(args, manifest, work, cp):
    suite = args.suite
    spec = manifest["fixtures"][suite]
    output = work / (suite + ".nt")
    if suite in FIXTURES:
        generator, _ = SUITES[FIXTURES[suite]]
        options = {"scale": spec["scale"]} if "scale" in spec else {}
        generator(str(output), **options)
    elif "products" in spec:
        unpack("bsbmtools-v0.2.zip", manifest, args.archives, work)
        bsbm(work / "bsbmtools-0.2", output, spec["products"])
    elif suite == "lubm100":
        unpack("uba1.7.zip", manifest, args.archives, work)
        lubm(work, output, spec, cp)
    elif suite == "watdiv-sf100":
        unpack("watdiv_v06.tar", manifest, args.archives, work)
        watdiv(work / "watdiv", output, spec["scale"], manifest["watdiv"], args.boost_include)
    else:
        raise ValueError(f"unknown generator for {suite}")
    return output
