"""An independent, frozen contract for the third subgroup campaign."""
import corpus_cohort_pack as panel
import corpus_controls as v2
from corpus_pack import digest, encoded, require

DRIVER = "3b5a555051cacb7ae4b45375840882f8f6b0445b"
TRANSFER = {
    "script": "84c44b168e328b55ccb5be0a318e4a459cb45d401e65d4b0a519a31c909d5540",
    "archive": "1bf756ec521730ad2e43fd7c80992c1739d0fa9ab18720d51598ed5530d25e4c",
    "groups-v3.json": "5d07dfcd4494b16496a73ace98115a64bd6fba84c52c42b9036372a0a9cdd6a5",
    "checked-v2.json": v2.INPUTS["checked-v2.json"],
}
MACHINES = {
    "wd2": {
        "transfer": TRANSFER,
        "boot": "8d225b02b129ec86300da75f3c97e9c1056c40585243aacede72aa78ca65034d",
        "trial_boot": "3be0d5dbb4133f9c379feec4581e89ce3a486aecf293ccc71c5c93a901b6abf0",
    },
    "wd1": {
        "transfer": dict(TRANSFER, script="1488279ed2ef965b2069e2fa533309fe464f26b64a6e228db4e736bdd2f9bc4a"),
        "boot": "5f8f99156a64dbd325bf92fda6a40fe5be5bb8183f72540fdd2a01ba454e3bf0",
        "trial_boot": "22f265cc1622e4c37de545e5341ba6eb61931326921eefaabd077b8259a33984",
    },
}
SOURCES = {
    "domain3": "8b631bad61c5af0c6761aaf58538dd0cbeb1ed38",
    "crj467": "adf1826bb29dd4ffcf7e0fd0198b901e267dfd56",
    "price1": "24c8d51d634c999d47ec6ba97911ae18f77c0809",
}
PACKAGES = {
    "domain3": "ad20fea317e504b78d0308ba26a379deff72ee8180e2d28de22c5768fc0c14f7",
    "crj467": "eaa1fbe1c48e086b7c5160e68f9ea5d3711be442a9920760597ee017c4138745",
    "price1": "716ecd036ec423e34f8d5a7c414a693d1650bed74dc4c7528019f780b96c92f3",
}
WORKERS = {
    "domain3": dict(ids="309678f11d8393d56aa442827081026351df2343c2bf6a19a2398624a9e3613b",
                    http="162c0314fd95c446fb51134ea8ea4268364bcca8e1ff2ac18a30adcd4eeb8b29"),
    "crj467": dict(ids="5922bad51ce2f84a1ff7d1267717a54ca6e6a314a1e59f658149fc0027c0c72d",
                   http="b7dd1d625d03ed4739dc852d722d6360f96c5f5a015506c83dea9377fec57495"),
    "price1": dict(ids="bdccd8c03c919b1b2ebaf0c549c5e7c6477113ee88b4c1e1ea8fc0574e317aa0",
                   http="0cc2b300328867a099c62bb3436de515e618c4163582606c58e7f1ef9af2deaa"),
}

BRIDGE = ("main", "disabled", "integrated", "bridge-scalar", "bridge-bits", "extended")
LABELS = ("main", "disabled", "meeting", "meeting_filter", "domain-scalar", "domain-bits")
COSTS = ("main", "disabled", "paired", "defer-direct", "meeting",
         "defer-forward", "defer-reverse", "defer-reuse", "defer-degree",
         "memo-paired", "union-paired", "seal-paired", "memo-meeting", "union-meeting", "seal-meeting",
         "weighted1-paired", "weighted4-paired", "weighted16-paired",
         "weighted1-meeting", "weighted4-meeting", "weighted16-meeting")
PHASES = {
    "bridge": ("anchor", BRIDGE), "labels": ("domains", LABELS), "costs": ("core", COSTS),
    "bridgeTime": ("anchor", BRIDGE), "labelsTime": ("domains", LABELS),
    "costTime": ("core", ("main", "disabled", "paired", "meeting", "defer-forward", "defer-reverse",
                         "memo-meeting", "union-meeting", "seal-meeting")),
    "pricedTime": ("core", ("meeting", "union-meeting", "seal-meeting", *COSTS[-3:])),
    "extraTime": ("covered", ("main", "disabled", *v2.SUPPORT, *v2.CLOSED, "extended")),
}


def plan():
    launches = [(("ids", "http"), ("bridge", "labels", "costs")),
                (("http", "ids"), ("bridgeTime", "labelsTime")),
                (("ids", "http"), ("costTime",)),
                (("http", "ids"), ("pricedTime", "extraTime"))]
    for modes, phases in launches:
        for mode in modes:
            for phase in phases:
                label = "price1" if PHASES[phase][0] == "core" else "domain3"
                yield f"{phase}-crj467-{label}-{mode}", (phase, mode)


TAGS = dict(plan())
WD1 = {k: v for k, v in TAGS.items() if v[0] in ("costTime", "pricedTime", "extraTime")}
WD2 = {k: v for k, v in TAGS.items() if k not in WD1}


def machine(tag):
    require(tag in TAGS, "unassigned v3 trial")
    return "wd1" if tag in WD1 else "wd2"


def inputs(observer):
    saved = v2.inputs(observer)
    extra = saved["extra-v2.json"]
    core = [k for k in saved["all-v2.json"] if k not in extra]
    groups = dict(core=core, covered=extra, domains=["c2rpqs/133", "c2rpqs/132", "c2rpqs/129"],
                  anchor=["c2rpqs/217"])
    require(digest(encoded(groups)) == TRANSFER["groups-v3.json"], "v3 cohort drift")
    return {"groups-v3.json": groups, "checked-v2.json": saved["checked-v2.json"]}


def policy(arm):
    delegated = arm in ("main", "disabled", "integrated", *v2.SUPPORT, *v2.CLOSED)
    controls = dict(v2.policy(arm if delegated else "disabled"), domain=None, bridge=None)
    if not delegated:
        if arm == "extended":
            controls.update(crj="auto", support="bits", closed="components", bridge="bits")
        elif arm in ("meeting_filter", "domain-scalar", "domain-bits"):
            controls.update(crj="meeting", factor="1", domain=None if arm == "meeting_filter" else arm[7:])
        elif arm in ("bridge-scalar", "bridge-bits"):
            controls.update(crj="meeting", bridge=arm[7:])
        else:
            require(arm in COSTS, "unregistered policy")
            controls.update(crj=arm)
    return controls


def contract(tag, observer):
    phase, mode = TAGS[tag]
    group, arms = PHASES[phase]
    keys = inputs(observer)["groups-v3.json"][group]
    _, base, candidate, _ = tag.split("-")
    workers = dict(main=WORKERS[base][mode], release=WORKERS[candidate][mode])
    options = panel.trial_options(keys, mode, arms, not phase.endswith("Time"), True, workers, observer["kernel"])
    options["policy_controls"] = {a: policy(a) for a in arms}
    options["factor_policy"] = {a: s["factor"] for a, s in options["policy_controls"].items() if s["factor"]}
    return keys, options


def preparation(root, observer, tag):
    transfer = MACHINES[machine(tag)]["transfer"]
    require((root / "v3.ready").read_text().split() == list(transfer.values()), "v3 transfer")
    for name, data in inputs(observer).items():
        require((root / name).read_bytes() == encoded(data), "v3 checked input")
    return transfer
