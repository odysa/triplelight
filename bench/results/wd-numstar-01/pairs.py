"""Compare selective routing against merge in six process pairs."""
from statistics import median

from check import require, verify


def selective(key):
    return key.partition("-")[0] in {"point", "other", "empty"}


def compare(base, refs, terms):
    ratios = {k: [] for k in refs}
    for i in range(1,7):
        runs = {}
        for name in ("v3","merge"):
            folder = base/f"pair-{i}-{name}"
            times, route, _ = verify(folder, refs, ("split",), terms)
            for key in refs:
                seek = name == "v3" and selective(key)
                require(route[key] == ("numeric-star-seek" if seek else "numeric-star-merge"), (folder,key))
            runs[name] = times["split"]
        for key in refs:
            ratios[key].append(median(runs["v3"][key])/median(runs["merge"][key]))
    for key, values in ratios.items():
        print(key, "adaptive/merge", round(median(values),4), "slower pairs", sum(x>1 for x in values))
    for seek in (False,True):
        group = [v for k,v in ratios.items() if selective(k)==seek]
        print("seek",seek,"paired medians", [round(median(row),4) for row in zip(*group)])


def specialize(base, refs, terms):
    """Compare per-query specialization, the original branch and forced merge."""
    groups = {}
    for i in range(1,7):
        samples = {}
        for name in ("v3", "special", "merge"):
            folder = base/f"trio-{i}-{name}"
            times, route, _ = verify(folder, refs, ("split",), terms)
            for key in refs:
                seek = name != "merge" and selective(key)
                require(route[key] == ("numeric-star-seek" if seek else "numeric-star-merge"), (folder,key))
            samples[name] = times["split"]
        for name in ("v3","merge"):
            for seek in (False,True):
                keys = [k for k in refs if selective(k) == seek]
                ratios = [median(samples["special"][k])/median(samples[name][k]) for k in keys]
                groups.setdefault((name,seek), []).append(median(ratios))
        for name,rows in samples.items():
            print(i, name, round(96e9/sum(map(sum,rows.values())),2), "q/s")
    for (name,seek),ratios in groups.items():
        print("special/"+name,"seek",seek,"median",round(median(ratios),4),
              "groups", [round(x,4) for x in ratios])
