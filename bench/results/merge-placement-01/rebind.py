"""Create a separate acquisition kit for locally rebuilt services. Never edit measured pins."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
SRC = HERE / "acquire"


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or linked input {path.name}")
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def prepare(control, candidate, output):
    receipt = json.loads((HERE / "receipt.json").read_bytes())
    pin = receipt["registration"]
    registration = SRC / "registration.json"
    controller = SRC / "study.py"
    if digest(registration) != pin or digest(controller) != receipt["controller"]:
        raise ValueError("historical registration or controller drift")
    data = json.loads(registration.read_bytes())
    services = {}
    for role, folder in (("main", control), ("fence", candidate)):
        for label, name in (("cli", "triplelight"), ("ids", "wdbench-ids")):
            services[f"{role}/{label}"] = digest(folder / name)
    if len(set(services.values())) != 4:
        raise ValueError("expected four distinct service files")
    data["title"] = "New acquisition of the six-layout PSO crossover"
    data["frozen"] = dict(parent_registration=pin, services=services)
    new = (json.dumps(data, indent=2) + "\n").encode("ascii")
    new_pin = sha256(new).hexdigest()
    code = controller.read_bytes()
    if code.count(pin.encode()) != 1:
        raise ValueError("unexpected controller")
    output.mkdir()
    for name, expected in data["inputs"].items():
        if digest(SRC / name) != expected:
            raise ValueError("historical input drift")
        shutil.copyfile(SRC / name, output / name)
    (output / "registration.json").write_bytes(new)
    (output / "study.py").write_bytes(code.replace(pin.encode(), new_pin.encode()))
    return new_pin


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print("NEW_REGISTRATION", prepare(args.control, args.candidate, args.output))
