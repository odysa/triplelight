//! Dedicated structural diagnostic for the anchored whole-query chain.
//! An arm token contains the memory limit in MiB and the traversal policy.
mod select_probe;

use std::io;
use triplelight::exec::{ChainMode, ChainOutcome, MemoryBudget};

struct Chain;

impl select_probe::Experiment for Chain {
    const USAGE: &'static str = "usage: wdbench-chain chain-v1 BASE";
    const DISK: &'static str = "chain-v1";
    const FIXTURE: &'static str = "chain-fixture-v1";

    fn budget(mode: &str) -> io::Result<MemoryBudget> {
        let (quota, policy) = mode
            .split_once('/')
            .ok_or_else(|| io::Error::other("missing policy"))?;
        let bytes = match quota {
            "32" => 32 << 20,
            "1024" => 1024 << 20,
            _ => return Err(io::Error::other("unsupported quota")),
        };
        let b = MemoryBudget::new(bytes).with_accounting();
        let choice = match policy {
            "off" => return Ok(b),
            "replay" => ChainMode::Replay,
            "weighted" => ChainMode::Weighted,
            "masked" => ChainMode::Masked,
            _ => return Err(io::Error::other("unsupported policy")),
        };
        Ok(b.with_anchored_chain(choice, 1 << 26, 100_000))
    }

    fn counters(runtime: &MemoryBudget) -> (&'static str, [u64; 10]) {
        let Some(r) = runtime.anchored_chain_report() else {
            return ("none", [0; 10]);
        };
        let outcome = match r.outcome {
            ChainOutcome::Complete => "complete",
            ChainOutcome::WorkLimit => "work_limit",
            ChainOutcome::RowLimit => "row_limit",
            ChainOutcome::Workspace => "workspace",
            ChainOutcome::Overflow => "overflow",
            ChainOutcome::Aborted => "aborted",
            _ => "unknown",
        };
        (
            outcome,
            [
                r.work,
                r.lookups,
                r.seeds,
                r.seeks,
                r.probes,
                r.initialization,
                r.arrivals,
                r.reductions,
                r.transfers,
                r.rows,
            ],
        )
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    select_probe::run::<Chain>()
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::storage::MemorySnapshot;

    #[test]
    fn arm_switching_is_request_local_and_preserves_identical_projected_copies() {
        let db = MemorySnapshot::from_ntriples("<urn:a> <urn:p> <urn:a> .\n".as_bytes()).unwrap();
        let query = "PREFIX : <urn:> SELECT ?x WHERE { :a :p*/(:p*|:p*)/:p* ?x }";
        for raw in ["ids", "owned"] {
            let mut reference = None;
            for size in ["32", "1024"] {
                for mode in ["off", "replay", "weighted", "masked", "off"] {
                    let mut bytes = Vec::new();
                    select_probe::request::<Chain>(
                        &db,
                        &format!("{raw}\t{size}/{mode}\t{query}"),
                        &mut bytes,
                    )
                    .unwrap();
                    let line = bytes.iter().position(|&b| b == b'\n').unwrap();
                    let body = &bytes[line + 1..];
                    let fields: Vec<_> = std::str::from_utf8(&bytes[..line])
                        .unwrap()
                        .split_ascii_whitespace()
                        .collect();
                    assert_eq!(fields.len(), 29);
                    assert_eq!(fields[0], "ok");
                    assert_eq!(fields[1], "2");
                    assert_eq!(fields[2], body.len().to_string());
                    assert_eq!(fields[15], "0");
                    assert_eq!(reference.get_or_insert_with(|| body.to_vec()), body);
                    if mode == "off" {
                        assert_eq!(fields[3], "none");
                        assert_eq!(fields[4..14], ["0"; 10]);
                    } else {
                        let work: Vec<_> = fields[4..14]
                            .iter()
                            .map(|v| v.parse::<u64>().unwrap())
                            .collect();
                        assert_eq!(fields[3], "complete");
                        assert_eq!(work[0], work[1..].iter().sum::<u64>());
                        assert_eq!(work[2], if mode == "replay" { 5 } else { 4 });
                        assert_eq!(work[9], 2);
                    }
                }
            }
        }
        for token in [
            "32",
            "-1/off",
            "1/replay",
            "32/scalar",
            "1024/weighted/other",
        ] {
            let mut bytes = Vec::new();
            assert!(
                select_probe::request::<Chain>(&db, &format!("ids\t{token}\t{query}"), &mut bytes)
                    .is_err()
            );
            assert!(bytes.is_empty());
        }
    }
}
