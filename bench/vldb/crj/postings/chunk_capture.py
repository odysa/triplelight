"""Fixed-sign, index-placement, weighing, pricing, stopping and compaction controls."""
from .chunk_model import family
from .index_capture import DIRECTORY as INDEX_ROOT, EXTRA, INDEX
from .sign_capture import main
from .sign_cases import CASES as ORIGINAL

REVISION = "09e1f74169a7336dcb596c1aa1f84b3ec8e14371"
DIRECTORY = INDEX_ROOT.parent / "sign-chunks"
POLICIES = {
    "linked": "linked4", "negative": "linked-negative4",
    "bitmap": "minority-bitmap4", "stride": "minority-stride4",
    "anchored": "minority-anchored4", "priced": "minority-priced4",
    "certified": "minority-certified4", "retain": "minority-certified-retain4",
}
WEIGHED = ("anchored", "priced", "certified", "retain")
OBSERVED = ("weight_labels", "weight_lower_no", "weight_lower_yes", "weight_ns")
PROBES = ("weight_reads", "weight_chunks")
CASES = {
    **ORIGINAL,
    "head-trade": (2048,) + (-1,)*2047,
    "head-tie": (-2047,) + (1,)*2047,
    "full-bound": tuple(family(64, False)),
    "certificate-bound": tuple(family(64, True)),
}


if __name__ == "__main__":
    main(REVISION, POLICIES, EXTRA, INDEX+OBSERVED+PROBES, CASES)
