//! Optional synthetic linear-frontier experiment. All generated graphs
//! are private scratch and all output columns are counters or labels.
use super::super::{evaluate, flow::bag};
use std::fs::{self, File};
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::PathBuf;
use triplelight::exec::{ComponentFlow, MemoryBudget, QueryErrorKind};
use triplelight::storage::MemorySnapshot;

fn setup(arm: &str, bytes: u64, vertices: usize, work: u64) -> MemoryBudget {
    let window = arm.starts_with("window-");
    let arm = arm.strip_prefix("window-").unwrap_or(arm);
    let b = MemoryBudget::new(bytes).with_accounting();
    let select = match arm {
        "off" => return b,
        "count" | "linear-count" => b.with_component_guard(vertices, work, false),
        "align" | "linear-align" => b.with_component_guard(vertices, work, true),
        "batch" | "linear-batch" => {
            b.with_component_flow(vertices, work, 8, ComponentFlow::Aligned { width: 1 })
        }
        _ => panic!("unknown arm"),
    };
    let select = if window {
        select.with_component_window()
    } else {
        select
    };
    if arm.starts_with("linear-") {
        select.with_component_linear_frontier()
    } else {
        select
    }
}

fn counters(b: &MemoryBudget) -> (String, [u64; 15]) {
    let Some(r) = b.component_report() else {
        return ("None".into(), [0; 15]);
    };
    (
        format!("{:?}", r.outcome),
        [
            r.vertices,
            r.frontier_bytes,
            r.flow_bytes,
            r.batches,
            r.work,
            r.lookups,
            r.closure_seeks,
            r.leading_seeks,
            r.spoke_seeks,
            r.counts,
            r.probes,
            r.initialization,
            r.candidates,
            r.relinks,
            r.migrations,
        ],
    )
}

#[test]
#[ignore = "registered synthetic FIFO experiment"]
fn registered() -> std::io::Result<()> {
    capture(false)
}

#[test]
#[ignore = "registered synthetic window diagnostic"]
fn registered_window() -> std::io::Result<()> {
    capture(true)
}

fn panel(windows: bool) -> &'static [&'static str] {
    const ARMS: [&str; 9] = [
        "off",
        "count",
        "linear-count",
        "align",
        "linear-align",
        "batch",
        "linear-batch",
        "window-batch",
        "window-linear-batch",
    ];
    if windows { &ARMS } else { &ARMS[..7] }
}

#[test]
fn both_window_index_pairings_are_active() {
    assert_eq!(panel(true).len(), 9);
    assert_eq!(&panel(true)[..7], panel(false));
    assert_eq!(&panel(true)[7..], ["window-batch", "window-linear-batch"]);
}

fn capture(windows: bool) -> std::io::Result<()> {
    let dir = PathBuf::from(std::env::var_os("WDBENCH_LINEAR_DIR").unwrap());
    let input = File::open(dir.join("matrix.tsv"))?;
    let mut out = BufWriter::new(File::create_new(dir.join("output.tsv"))?);
    let text = fs::read_to_string(dir.join("query.rq"))?;
    let mut current = None;
    let mut db = None;
    let mut attempted = 0;
    let mut mismatches = 0;
    for line in BufReader::new(input).lines() {
        let line = line?;
        let fields: Vec<_> = line.split('\t').collect();
        let [ticket, hit, policy, bytes, vertices, work] = fields.as_slice() else {
            panic!("malformed matrix");
        };
        let ticket = ticket.parse::<usize>().unwrap();
        let bytes = bytes.parse().unwrap();
        let vertices = vertices.parse().unwrap();
        let work = work.parse().unwrap();
        if current != Some(ticket) {
            let file = File::open(dir.join(format!("{ticket}.nt")))?;
            db = Some(MemorySnapshot::from_ntriples(file)?);
            current = Some(ticket);
        }
        let graph = db.as_ref().unwrap();
        let expected: Vec<[String; 3]> = if *hit == "1" {
            (0..4)
                .map(|i| {
                    [
                        "urn:c0000000".into(),
                        "urn:leaf".into(),
                        format!("urn:z{i}"),
                    ]
                })
                .collect()
        } else {
            Vec::new()
        };
        for (raw, delivery) in [(true, "ids"), (false, "owned")] {
            for &arm in panel(windows) {
                let b = setup(arm, bytes, vertices, work);
                let status = match evaluate(graph, &text, &b, raw) {
                    Ok(result) => {
                        if bag(Ok(result)) == expected {
                            "ok"
                        } else {
                            "mismatch"
                        }
                    }
                    Err(QueryErrorKind::ResourceLimit) => "memory",
                    Err(_) => "failure",
                };
                attempted += 1;
                mismatches += usize::from(!matches!(status, "ok" | "memory"));
                let (decision, guard) = counters(&b);
                let a = b.report().unwrap();
                let ledger = [
                    a.peak_reserved_bytes,
                    a.admitted_bytes,
                    a.materialized_rows,
                    a.refusals,
                    a.refused_bytes,
                    a.reserved_bytes,
                    a.spill_bytes,
                    a.live_spill_bytes,
                    a.cleanup_failures,
                ];
                write!(
                    out,
                    "{ticket}\t{policy}\t{delivery}\t{arm}\t{status}\t{decision}"
                )?;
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
        eprintln!("completed {ticket} {policy}");
    }
    assert!(attempted > 0);
    assert_eq!(mismatches, 0);
    eprintln!("{attempted} frontier tickets");
    Ok(())
}
