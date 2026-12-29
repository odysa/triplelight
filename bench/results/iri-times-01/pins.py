"""Read-only adapter for the frozen per-worker launch verifier."""

def program(reg, job):
    role = "stock" if job["arm"] == "stock" else "candidate"
    return reg["builds"][role]["executables"][job["mode"]]
