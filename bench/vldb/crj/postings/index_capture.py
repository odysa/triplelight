"""Compare full and exact-prefix controls with lists and bitmap sign indexes."""
from .sign_capture import DIRECTORY as PREFIX_DIRECTORY, main

REVISION = "d12dae844b80015eb5248bd69be804daba025efb"
DIRECTORY = PREFIX_DIRECTORY.parent / "sign-index"
POLICIES = {
    "linked": "linked4", "minority": "minority4", "list": "minority-list4",
    "bitmap": "minority-bitmap4", "exact": "minority-exact4",
    "list-exact": "minority-list-exact4", "bitmap-exact": "minority-bitmap-exact4",
}
EXTRA = ("mark_ns", "retention_ns", "marked_labels")
INDEX = ("indexed_labels", "selected_labels", "index_words")


if __name__ == "__main__":
    main(REVISION, POLICIES, EXTRA, INDEX)
