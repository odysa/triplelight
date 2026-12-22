//! Single-threaded structural diagnostic. Numeric fixtures only.
//! Every ticket is flushed before proceeding to the next ticket.
use super::{bag, evaluate, fixture, reference};
use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};
use triplelight::exec::{ComponentFlow as Mode, MemoryBudget};

fn parse_postings(rows: &str, max_rows: usize) -> Vec<Vec<usize>> {
    let lists: Vec<_> = rows
        .split('|')
        .map(|row| {
            if row == "-" {
                return Vec::new();
            }
            let keys: Vec<usize> = row.split(',').map(|v| v.parse().unwrap()).collect();
            assert!(keys.windows(2).all(|w| w[0] < w[1]));
            assert!(keys.last().is_some_and(|&x| x <= 16384));
            keys
        })
        .collect();
    assert!((1..=max_rows).contains(&lists.len()));
    lists
}

fn configured(arm: &str, n: usize) -> MemoryBudget {
    let window = arm.starts_with("window-");
    let arm = arm.strip_prefix("window-").unwrap_or(arm);
    let linear = arm.starts_with("linear-");
    let arm = arm.strip_prefix("linear-").unwrap_or(arm);
    let b = MemoryBudget::new(32 << 20).with_accounting();
    let mode = match arm {
        "off" => return b,
        "reset-count" | "reset-align" => {
            return b.with_component_guard(n + 1, 1 << 22, arm == "reset-align");
        }
        "count-1" => Mode::Scalar { width: 1 },
        "count-2" => Mode::Scalar { width: 2 },
        "count-all" => Mode::Scalar { width: usize::MAX },
        "seek-1" => Mode::Aligned { width: 1 },
        "seek-2" => Mode::Aligned { width: 2 },
        "seek-all" => Mode::Aligned { width: usize::MAX },
        "omit" => Mode::Omit,
        "coin-0" => Mode::Calibrated { seed: 0 },
        "coin-1" => Mode::Calibrated { seed: 1 },
        "coin-max" => Mode::Calibrated { seed: u64::MAX },
        _ => panic!("unknown flow arm"),
    };
    let b = b.with_component_flow(n + 1, 1 << 22, n, mode);
    let b = if linear {
        b.with_component_linear_frontier()
    } else {
        b
    };
    if window { b.with_component_window() } else { b }
}

fn counters(b: &MemoryBudget) -> (String, [u64; 13]) {
    let Some(r) = b.component_report() else {
        return ("None".into(), [0; 13]);
    };
    (
        format!("{:?}", r.outcome),
        [
            r.vertices,
            r.frontier_bytes,
            r.flow_bytes,
            r.batches,
            r.omissions,
            r.work,
            r.lookups,
            r.closure_seeks,
            r.leading_seeks,
            r.spoke_seeks,
            r.counts,
            r.probes,
            r.initialization,
        ],
    )
}

#[test]
#[ignore = "registered synthetic support diagnostic"]
fn registered() -> std::io::Result<()> {
    capture(false)
}

#[test]
#[ignore = "registered synthetic window diagnostic"]
fn registered_window() -> std::io::Result<()> {
    capture(true)
}

fn panel(windows: bool) -> Vec<String> {
    let arms = [
        "off",
        "reset-count",
        "reset-align",
        "count-1",
        "count-2",
        "count-all",
        "seek-1",
        "seek-2",
        "seek-all",
        "omit",
        "coin-0",
        "coin-1",
        "coin-max",
    ];
    let mut panel: Vec<_> = arms.iter().map(|&a| a.to_owned()).collect();
    if windows {
        for prefix in ["window-", "linear-", "window-linear-"] {
            panel.extend(arms[3..].iter().map(|name| format!("{prefix}{name}")));
        }
    }
    panel
}

#[test]
fn all_active_windows_have_a_comparable_arm() {
    let original = panel(false);
    let controls = panel(true);
    assert_eq!(controls.len(), 43);
    assert_eq!(controls[..13], original);
    for (i, arm) in original[3..].iter().enumerate() {
        assert_eq!(controls[13 + i], format!("window-{arm}"));
        assert_eq!(controls[23 + i], format!("linear-{arm}"));
        assert_eq!(controls[33 + i], format!("window-linear-{arm}"));
    }
}

fn capture(windows: bool) -> std::io::Result<()> {
    let input = File::open(std::env::var_os("WDBENCH_FLOW_INPUT").unwrap())?;
    let mut out = BufWriter::new(File::create_new(
        std::env::var_os("WDBENCH_FLOW_OUTPUT").unwrap(),
    )?);
    let arms = panel(windows);
    let mut attempted = 0;
    let mut mismatches = 0;
    for (id, line) in BufReader::new(input).lines().enumerate() {
        let line = line?;
        let (left, right) = line.split_once('\t').unwrap();
        let primary = parse_postings(left, 8);
        let fixed = parse_postings(right, 9);
        let (db, q) = fixture(&primary, &fixed);
        let exact = reference(&primary, &fixed);
        for (raw, label) in [(true, "ids"), (false, "owned")] {
            for arm in &arms {
                let b = configured(arm, primary.len());
                let (status, count) = match evaluate(&db, &q, &b, raw) {
                    Ok(result) => {
                        let actual = bag(Ok(result));
                        let status = if actual == exact { "ok" } else { "mismatch" };
                        (status.to_string(), actual.len())
                    }
                    Err(reason) => (format!("{reason:?}"), 0),
                };
                attempted += 1;
                mismatches += usize::from(status != "ok");
                let (decision, guard) = counters(&b);
                let r = b.report().unwrap();
                let ledger = [
                    r.peak_reserved_bytes,
                    r.admitted_bytes,
                    r.materialized_rows,
                    r.materialized_bytes,
                    r.refusals,
                    r.refused_bytes,
                    r.spill_bytes,
                    r.unwound_bytes,
                    r.reserved_bytes,
                    r.live_spill_bytes,
                    r.cleanup_failures,
                ];
                write!(out, "{id}\t{label}\t{arm}\t{status}\t{count}\t{decision}")?;
                for v in guard.into_iter().chain(ledger) {
                    write!(out, "\t{v}")?;
                }
                if windows {
                    let reads = b
                        .component_report()
                        .map_or([0, 0], |r| [r.window_reads, r.window_directory]);
                    write!(out, "\t{}\t{}", reads[0], reads[1])?;
                }
                writeln!(out)?;
                out.flush()?;
            }
        }
    }
    assert!(attempted > 0);
    assert_eq!(mismatches, 0);
    eprintln!("{attempted} flow tickets");
    Ok(())
}
