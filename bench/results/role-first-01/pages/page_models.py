"""Recompute the registered predictions from prior aggregate ledgers and Links calibration work."""

from replay import LIMIT, require

PAGES = {
    "pin": ("10.Pin", 6),
    "replace": ("10.Last", 6),
    "fill": ("10.Fill", 6),
    "fill12": ("12.Fill", 7),
    "fill16": ("16.Fill", 9),
}
ARMS = ("FX", "local", "both", "empty", "pinned", *PAGES)
INVERSE = {"both", "empty"}


def predict(arm, calibration, link, single, pages):
    """Each work vector starts with missed positions and their logical byte charge."""
    n = link["inventory"][0]
    if arm == "FX":
        return dict(positions=n, decoded=n, hits=0, capacity_bytes=0)

    capacity = calibration["link_payload_bytes"]
    optional = {}
    if arm in PAGES:
        name, words = PAGES[arm]
        pair_bytes = 2 * 4 * words
        capacity -= capacity % pair_bytes
        vector = pages["variants"][name]
        missed, _, refused, _, skipped, replaced, installed, tag_refusals, _ = vector
        refused += tag_refusals
        optional["replaced"] = replaced
        if not capacity:
            # Without space for a page pair the worker bypasses table operations.
            require(not installed and n == missed, "model predicts reuse with no page pair")
            refused = 0
    elif arm == "pinned":
        vector = single["variants"]["Split.First"]
        missed, _, installed, refused, skipped, _, _ = vector
        optional["replaced"] = 0
    else:
        vector = link[arm]
        missed, _, lookups, hits, inverse_hits, installed, skipped, refused = vector
        require(lookups == n and hits == n - missed, "link model inventory")
        optional["inverse_hits"] = inverse_hits

    if capacity:
        # Replace only the miss-dependent portion of historical local reader work.
        optional["read_bytes"] = calibration["read_bytes"] - link["local"][1] + vector[1]
    return dict(positions=n, decoded=missed, hits=n - missed, installed=installed,
                refused=refused, skipped=skipped, capacity_bytes=capacity, **optional)


def predictions(prior, panels, link, single, pages):
    local = {r["panel"]: r for r in prior if r["arm"] == "local" and not r["block"]}
    require(local.keys() == link.keys() == single.keys() == pages.keys() == panels.keys(), "model roster")
    for name, panel in panels.items():
        for model in (link, single, pages):
            require(model[name]["part"] == panel["partition"], name + " model layout")
    return {
        name: {a: predict(a, local[name], link[name], single[name], pages[name]) for a in ARMS}
        for name in panels
    }


def check(worker, arm, predicted, keys, where):
    """Check link capacity, admission accounting, decode credits and each applicable prediction."""
    search = worker["search"]
    n = search["positions"]
    require(type(n) is int and n >= 0, where + " position count")
    require(("links" in worker) == (arm != "FX") and "cover" not in worker, where + " policy")
    t = worker.get("links", {})
    if arm != "FX":
        require(set(t) == set(keys) | {"requested"} and t["requested"] == [arm, LIMIT], where + " request")
        require(all(type(t[k]) is int and t[k] >= 0 for k in keys), where + " link counter")
        size = t["capacity_bytes"]
        require(t["payload_bytes"] == size <= LIMIT, where + " allocation")
        due = n if size else 0
        require(t["inverse_hits"] <= t["hits"] <= t["lookups"] == due, where + " lookup")
        misses = due - t["hits"]
        saves = t["installed"] + t["skipped"] + t["refused"]
        require(saves == misses * (2 if arm in INVERSE else 1), where + " write accounting")
        require(t["replaced"] <= t["installed"] and 0 <= t["installed"] - t["seeded"] <= misses,
                where + " installation")
        if arm in INVERSE:
            require(t["seeded"] + t["skipped"] <= misses, where + " inverse accounting")
        else:
            require(not t["inverse_hits"] and not t["seeded"], where + " unexpected crossing")

    observed = dict(t, positions=n, decoded=search["work"]["decoded"],
                    read_bytes=search["work"]["read_bytes"], hits=t.get("hits", 0),
                    capacity_bytes=t.get("capacity_bytes", 0))
    require(observed["decoded"] + observed["hits"] == n, where + " decoded positions")
    for key, expected in predicted.items():
        require(observed[key] == expected, where + " prediction for " + key)
