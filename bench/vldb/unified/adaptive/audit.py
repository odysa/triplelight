"""Run structure checks on the standalone experiment outside the production workspace."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    with tempfile.TemporaryDirectory(prefix="tl-adaptive-") as tmp:
        root = Path(tmp)
        (root / "adaptive").mkdir()
        for path in HERE.rglob("*.rs"):
            target = root / "adaptive" / path.relative_to(HERE)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, target)
        for name in ("contract", "verify", "operations", "permutations"):
            shutil.copyfile(HERE.parent / (name + ".rs"), root / (name + ".rs"))
        (root / "Cargo.toml").write_text(
            '[package]\nname="bidirectional"\nversion="0.0.0"\nedition="2021"\n'
            '[[bin]]\nname="adaptive"\npath="adaptive/main.rs"\n'
            '[[bin]]\nname="panel"\npath="adaptive/panel.rs"\n'
            '[[bin]]\nname="conformance"\npath="adaptive/conformance.rs"\n'
        )
        # This temporary workspace lives outside the checkout's toolchain override.
        env = dict(os.environ, RUSTUP_TOOLCHAIN="1.100.0", NO_COLOR="1", CARGO_BUILD_JOBS="1",
                   CARGO_TARGET_DIR=str(root / "target"), CARGO_INCREMENTAL="0")
        result = subprocess.run(["deslop-please"], cwd=root, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(result.stdout)
        if (result.returncode or "scip failed" in result.stdout or
                "deslop-please: ok" not in result.stdout):
            raise RuntimeError("standalone deslop failed")
        subprocess.run(["cargo", "+1.100.0", "clippy", "--all-targets", "--", "-D", "warnings"],
                       cwd=root, env=env, check=True)


if __name__ == "__main__":
    main()
