//! Separate structural diagnostic for mandatory-star absence checks.
//! No timing protocol, no scratch, no query or error text in receipts.
mod select_probe;

use std::io;
use triplelight::exec::{ComponentOutcome, MemoryBudget};

struct Component;

impl select_probe::Experiment for Component {
    const USAGE: &'static str = "usage: wdbench-component component-v1 BASE";
    const DISK: &'static str = "component-v1";
    const FIXTURE: &'static str = "component-fixture-v1";
    fn budget(mode: &str) -> io::Result<MemoryBudget> {
        let base = MemoryBudget::new(32 << 20).with_accounting();
        Ok(match mode {
            "off" => base,
            "scalar" => base.with_component_guard(4096, 65_536, false),
            "aligned" => base.with_component_guard(4096, 65_536, true),
            "tiny" => base.with_component_guard(16, 64, true),
            _ => return Err(io::Error::other("unsupported policy")),
        })
    }

    fn counters(runtime: &MemoryBudget) -> (&'static str, [u64; 10]) {
        let Some(r) = runtime.component_report() else {
            return ("none", [0; 10]);
        };
        let code = match r.outcome {
            ComponentOutcome::Empty => "empty",
            ComponentOutcome::Witness => "witness",
            ComponentOutcome::UnknownTerm => "unknown_term",
            ComponentOutcome::VertexLimit => "vertex_limit",
            ComponentOutcome::WorkLimit => "work_limit",
            ComponentOutcome::Workspace => "workspace",
            ComponentOutcome::Aborted => "aborted",
            _ => "unknown",
        };
        (
            code,
            [
                r.vertices,
                r.frontier_bytes,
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
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    select_probe::run::<Component>()
}
#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::storage::{MemorySnapshot, Snapshot};

    fn reply(db: &impl Snapshot, kind: &str, mode: &str, text: &str) -> (Vec<String>, Vec<u8>) {
        let mut raw = Vec::new();
        select_probe::request::<Component>(db, &format!("{kind}\t{mode}\t{text}"), &mut raw)
            .unwrap();
        let eol = raw.iter().position(|&b| b == b'\n').unwrap();
        let header: Vec<_> = std::str::from_utf8(&raw[..eol])
            .unwrap()
            .split_ascii_whitespace()
            .map(str::to_owned)
            .collect();
        let body = raw[eol + 1..].to_vec();
        assert_eq!(header.len(), 29);
        assert_eq!(header[2], body.len().to_string());
        assert_eq!(header[15], "0");
        (header, body)
    }

    #[test]
    fn gate_outcomes_and_result_bags_are_separate_in_both_modes() {
        let input = "<urn:x> <urn:leaf> <urn:a> .
<urn:x> <urn:p> <urn:other> .
<urn:i> <urn:g> <urn:z> .
<urn:t> <urn:q> <urn:t> .\n";
        let text = "SELECT * WHERE { ?x <urn:leaf> ?a . <urn:i> <urn:g> ?b . ?x <urn:p>/<urn:q>* <urn:t> }";
        for hit in [false, true] {
            let extra = if hit {
                "<urn:x> <urn:p> <urn:t> .\n"
            } else {
                ""
            };
            let db = MemorySnapshot::from_ntriples(format!("{input}{extra}").as_bytes()).unwrap();
            for kind in ["ids", "owned"] {
                let (old, reference) = reply(&db, kind, "off", text);
                assert_eq!(old[0], "ok");
                assert_eq!(old[1], if hit { "1" } else { "0" });
                assert_eq!(old[3], "none");
                for mode in ["scalar", "aligned", "tiny"] {
                    let (code, body) = reply(&db, kind, mode, text);
                    assert_eq!(code[3], if hit { "witness" } else { "empty" });
                    assert_eq!(body, reference);
                }
            }
        }
    }

    #[test]
    fn invalid_input_and_oversized_frames_cannot_return_partial_bodies() {
        let db = MemorySnapshot::from_ntriples("".as_bytes()).unwrap();
        let (header, body) = reply(&db, "ids", "aligned", "malformed query");
        assert!(body.is_empty());
        assert_eq!(header[0], "syntax");
        assert_eq!(header[3], "none");
        for line in ["", "ids bad query", "bad\toff\tquery", "ids\tbad\tquery"] {
            let mut bytes = Vec::new();
            assert!(select_probe::request::<Component>(&db, line, &mut bytes).is_err());
            assert!(bytes.is_empty());
        }
    }
}
