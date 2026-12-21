"""Frozen acquisition order for dual-anchor replay and the incumbent controls."""
from . import chunk_capture, mask_model
from .sign_capture import main

REVISION = "7c748e13417dc9c9bb5f5ef7ee89fe6f7448c598"
DIRECTORY = chunk_capture.DIRECTORY.parent / "sign-masks"
POLICIES = {
    **{a: chunk_capture.POLICIES[a] for a in ("linked", "negative", "bitmap", "certified")},
    **{a: f"minority-{a}4" for a in mask_model.ARMS},
}
CASES = {
    **{k: chunk_capture.CASES[k] for k in ("yes-first", "no-first", "late", "all", "none")},
    "free-count-loss": (1, 1, 1, -3, -1),
    "full-bound": tuple(mask_model.family(32, False)),
    "certificate-bound": tuple(mask_model.family(32, True)),
    "incumbent-hit": tuple(mask_model.obstruction(32, 1)),
    "trial-miss": tuple(mask_model.obstruction(32, 43)),
    "regret-bound": tuple(mask_model.obstruction(32, 45)),
    "early-negative": tuple(mask_model.obstruction(32, 30)),
    "eager-resume": (33, -33)*256,
    "eager-loss": (40,)*128,
    "sparse-positives": (-40, 1, *([-40]*30))*8,
}


if __name__ == "__main__":
    main(REVISION, POLICIES, chunk_capture.EXTRA,
         chunk_capture.INDEX+chunk_capture.OBSERVED+chunk_capture.PROBES, CASES)
