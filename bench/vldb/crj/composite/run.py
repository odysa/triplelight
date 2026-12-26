"""Standalone and package entry point for offline CI verification."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
import unittest

if __name__ == "__main__" and not __package__:
    # Direct execution under -I omits both cwd and the script directory.
    package = Path(__file__).resolve().parent
    sys.path.insert(0, str(package.parent))
    __package__ = package.name

from .evidence import audit
from .projection import Invalid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true", help="also run negative controls")
    parser.add_argument("--three", action="store_true", help="extend with model-only tiny graphs")
    args = parser.parse_args()
    if args.test:
        from . import test_oracle, test_release

        suite = unittest.defaultTestLoader.loadTestsFromModule(test_oracle)
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(test_release))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful():
            return 1
    try:
        result = audit()
        if args.three:
            from .independently import crosscheck, small

            with redirect_stdout(sys.stderr):
                crosscheck("model-only", small())
    except Invalid as exc:
        print(f"Capture validation failed ({exc})", file=sys.stderr)
        return 1
    except (OSError, EOFError, ValueError):
        print("Capture validation failed", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
