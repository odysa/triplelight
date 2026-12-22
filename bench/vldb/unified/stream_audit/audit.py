"""Rebuild a diagnostic report without executing or importing either native worker."""

from . import archive, reference, relation, run
from .archive import require
from .run import same, text


def controls(primary, pages, image):
    """Link equivalent image identities and keep primary proof failures on their own ledger."""
    ordinary = text(primary["result/matrix.json"])["attempts"]
    broader = text(primary["result/scan-results.json"])["attempts"]
    require(len(ordinary) == 22 and ordinary.keys() == broader.keys(), "primary roster")
    bases, panels, matches = {}, {"ordinary": [], "broad": []}, []
    for launch, row in ordinary.items():
        begin, verify, _, _ = row["phases"]
        broad = broader[launch]["phases"][0]
        require(begin["status"] == "ok", "primary build")
        for label, task in (("ordinary", verify), ("broad", broad)):
            require(
                task["action"] == "proof" and task["status"] in ("ok", "timeout"),
                "proof outcome",
            )
            if task["status"] == "timeout":
                panels[label].append(launch)
        if begin["image"] == image:
            same(
                begin["sections"],
                pages["sections"],
                "different accounting of identical images",
            )
            matches.append(launch)
        bases[launch] = dict(
            image=begin["image"],
            wall_ns=begin["process"]["wall_ns"],
            rss_bytes=begin["process"]["max_rss_bytes"],
            temporary_bytes=begin["process"]["temporary_peak_sampled_bytes"],
        )
    require(
        sorted(matches) == ["00-F-runs-reverse", "01-F-runs-reverse"],
        "grammar identity",
    )
    require(
        panels["ordinary"] == ["01-F-runs-reverse"] and len(panels["broad"]) == 16,
        "failed proof scope",
    )
    return dict(same_grammar_image=sorted(matches), proof_timeouts=panels, starts=bases)


def replay(files, index, primary):
    data = run.replay(files, index, primary)
    full, small, info = reference.read(files, primary)
    grammar = relation.grammar(files, data)
    strips = {arm: relation.strip(files, data, arm, full, small) for arm in run.GRIDS}
    main = controls(primary, grammar, data["images"]["pages"]["image"])
    jobs = data["processes"]
    return dict(
        capture_sha256=archive.RAW,
        expanded_sha256=archive.PUBLIC,
        summary=dict(
            child_processes=len(jobs),
            cold_files=sum(bool(v["cold_pages"]) for v in jobs.values()),
            failed=[key for key, value in jobs.items() if value["status"] != "ok"],
            equal_complete_scans=sum(x["scan_count"] for x in strips.values()),
            equal_samples=sum(x["prefix"]["requests"] for x in strips.values()),
            sample_rows=sum(x["prefix"]["rows"] for x in strips.values()),
            scan_rows=run.N * sum(x["scan_count"] for x in strips.values()),
        ),
        run=data,
        sort=info,
        grammar=grammar,
        strips=strips,
        primary=main,
    )


def report(packet):
    return replay(*archive.read_packet(packet), archive.primary())
