"""Keep the failed path campaign separate from the larger-heap diagnostic increments."""

import argparse
from pathlib import Path

from ..cardinality import volume_acquire, volume_checked, volume_io
from ..cardinality.capture import canonical
from . import calibrated_union as direct, output_extension as output
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest

BASE = "ec0932700d1a1cbc6d8ce6d5407b5fbc51f165656b3fbd60b256b1c9e6d79862"
SIZES = {
    "primary": (23, 230, "b0f5039a41a92258d0183a67b9a340c57730b648f25541517132a4ba8cfdf836"),
    "repeat": (1, 69, "c380a57eb07e057279587e9a9882264d370b8d347c0da95c8557cded8ffd4031"),
    "secondary": (0, 85, "3eddb1ca284db6dd695f4cffb3c0f7bc9472e003c0067a77c76d7a4dcc7c86a5"),
}


def stages(roster, earlier, groups):
    """Controls are rechecked and never enter an incremental stage."""
    controls, focus, secondary = (roster[k] for k in ("controls", "focus", "secondary"))
    full = controls + focus + secondary
    require(len(full) == len(set(full)) and full == roster["roster"], "overlapping path cohorts")
    require(set(groups) == set(SIZES), "unexpected path stage")
    used, completed, result = set(), {}, []
    for phase in SIZES:
        raw = groups[phase]
        require(all(type(n) is int and n >= 0 for n in raw.values()), "invalid path result")
        require(used.isdisjoint(raw), "the same path answer was counted twice")
        used.update(raw)
        checked = set(raw) & set(controls)
        require(phase != "secondary" or not checked, "control in secondary cohort")
        require(all(earlier[k].exact == raw[k] for k in checked), "different control length")
        new = {k: n for k, n in raw.items() if k not in checked}
        if phase == "secondary":
            domain, accepted = direct.increment(secondary, {}, new)
        else:
            domain, accepted = direct.increment(focus, completed, completed | new)
            completed.update(accepted)
        result.append((phase, domain, accepted, len(checked), digest(canonical(raw))))
    require(used >= set(controls), "missing path control")
    return result


def register():
    roster, _, data = volume_checked.verify(volume_io.EVIDENCE)
    require([len(roster[k]) for k in ("controls", "focus", "secondary")] == [24, 306, 151],
            "changed path stage widths")
    groups = {phase: {key: size for key, (_, size) in answers.items()} for phase, answers in data.items()}
    return roster, groups


def promote(checkout):
    sources, lower = direct.promote(checkout, diagnostic=True)
    widths = output.layout(checkout)
    prior = output.summarize(sources, lower, widths)
    require(digest(encoded(prior)) == BASE, "changed calibrated and extended direct stages")
    proofs, _ = output.known(sources)
    roster, groups = register()
    history = {}
    for phase, domain, new, controls, pin in stages(roster, proofs, groups):
        require((controls, len(new), pin) == SIZES[phase], "changed path stage")
        receipt = dict(plan=volume_acquire.PIN, capture=volume_checked.RECEIPT, answers=pin,
                       controls=controls, diagnostic=True, failed_heap_credit=0)
        sources = output.append(sources, lower, "path_" + phase, domain, new, digest(encoded(prior)), receipt)
        prior = output.summarize(sources, lower, widths)
        history[phase] = dict(summary=digest(encoded(prior)), corpus=prior["corpus"],
                              delivery=prior["delivery"]["all"],
                              refusals={k: v["statuses"]["memory_limit"] for k, v in prior["attempts"].items()
                                        if k.endswith("-meeting")})
    return sources, lower, history


def summarize(checkout):
    sources, lower, history = promote(checkout)
    return dict(stages=history, cumulative=output.summarize(sources, lower, output.layout(checkout)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout))
