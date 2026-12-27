#![cfg(unix)]

use triplelight::embedded::Database;
use triplelight::exec::{Entailment, Interrupt, MemoryBudget, Options, QueryErrorKind};

#[test]
fn explain_uses_the_pinned_snapshot_and_keeps_query_results() {
    let db = Database::in_memory();
    db.update("INSERT DATA { <urn:a> <urn:p> <urn:b> }").unwrap();
    let old = db.read();
    db.update("INSERT DATA { <urn:c> <urn:p> <urn:d> }").unwrap();
    let query = "SELECT ?s WHERE { ?s <urn:p> ?o }";

    let before = db.query_json(query).unwrap();
    let old_report = old.explain(query, Entailment::Simple).unwrap();
    let new_report = db.explain(query, Entailment::Simple).unwrap();

    assert!(old_report.contains("patterns=1 in=1 out=1 "), "{old_report}");
    assert!(new_report.contains("patterns=1 in=1 out=2 "), "{new_report}");
    assert_eq!(db.query_json(query).unwrap(), before);
}

#[test]
fn explain_rejects_updates_and_reports_an_empty_plan() {
    let db = Database::in_memory();
    let text = "INSERT DATA { <urn:a> <urn:p> <urn:b> }";
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let err = triplelight::exec::plan_trace::explain(&snapshot, text, &Default::default()).unwrap_err();
    assert_eq!(err.kind, QueryErrorKind::Syntax);
    assert!(db.explain("SELECT ?v WHERE { VALUES ?v { 1 } }", Entailment::Simple).unwrap()
        .contains("No basic graph pattern was traced."));
}

#[test]
fn explain_respects_the_query_deadline() {
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let interrupt = Interrupt::with_deadline(std::time::Instant::now());
    let options = Options { interrupt: Some(&interrupt), ..Default::default() };
    let error = triplelight::exec::plan_trace::explain(&snapshot, "ASK { ?s ?p ?o }", &options).unwrap_err();
    assert_eq!(error.kind, QueryErrorKind::Timeout);
}

#[test]
fn explain_reports_the_operator_tree_and_request_scoped_phase_totals() {
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let query = "SELECT ?bucket (COUNT(*) AS ?n) WHERE { VALUES ?x { 1 2 3 } BIND((?x + 1) AS ?bucket) FILTER(?bucket > 1) } GROUP BY ?bucket ORDER BY DESC(?n)";
    let report = triplelight::exec::plan_trace::explain(&snapshot, query, &Default::default()).unwrap();
    for expected in ["Observed operator tree", "OrderBy keys=1", "Group keys=1 aggregates=1", "Filter", "Extend ?bucket", "Values variables=1 rows=3"] {
        assert!(report.contains(expected), "missing {expected:?}:\n{report}");
    }
    assert!(report.contains("bindings_in=") && report.contains("calls=1"), "{report}");
    assert!(report.contains("Phase timings (microseconds; nested work may overlap)"), "{report}");
    for phase in ["parse_us=", "bgp_us=", "group_us=", "count_us=", "sort_us=", "filter_us=", "extend_us=", "join_us="] {
        assert!(report.contains(phase), "missing {phase}:\n{report}");
    }
}

fn phase(report: &str, name: &str) -> u64 {
    report.split_whitespace().find_map(|field| field.strip_prefix(name)?.parse().ok()).unwrap()
}

#[test]
fn pushed_filter_stays_in_the_existing_bgp_phase() {
    let data = (0..100).map(|n| format!("<urn:s{n}> <urn:p> \"{n}\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n")).collect::<String>();
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let report = triplelight::exec::plan_trace::explain(&snapshot, "SELECT ?s WHERE { ?s <urn:p> ?n FILTER(?n > 50) }", &Default::default()).unwrap();
    assert!(phase(&report, "bgp_us=") > 0, "{report}");
    assert_eq!(phase(&report, "filter_us="), 0, "pushed filter was counted twice:\n{report}");
}

#[test]
fn flat_count_path_records_the_filter_and_bgp_children() {
    let data = (0..2_000).map(|n| format!("<urn:r{n}> <urn:reviewFor> <urn:p> .\n<urn:r{n}> <urn:date> \"2\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n")).collect::<String>();
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let options = Options { count_pushdown: false, ..Default::default() };
    let query = "SELECT ?p (COUNT(?r) AS ?n) WHERE { ?r <urn:reviewFor> ?p . ?r <urn:date> ?d FILTER(?d > 1) } GROUP BY ?p";
    let report = triplelight::exec::plan_trace::explain(&snapshot, query, &options).unwrap();
    let tree = report.split("Observed operator tree").nth(1).unwrap().split("Phase timings").next().unwrap();
    let lines: Vec<&str> = tree.lines().collect();
    let find = |label: &str| lines.iter().enumerate().find(|(_, line)| line.trim_start().starts_with(label)).map(|(i, line)| (i, *line)).unwrap_or_else(|| panic!("missing {label:?} from observed tree:\n{report}"));
    let (group_pos, group) = find("- Group keys=1 aggregates=1");
    let (filter_pos, filter) = find("- Filter");
    let (bgp_pos, bgp) = find("- BGP patterns=2");
    let indent = |line: &str| line.len() - line.trim_start().len();
    assert!(group_pos < filter_pos && filter_pos < bgp_pos, "unexpected tree order:\n{report}");
    assert_eq!(indent(filter), indent(group) + 2, "Filter is not a Group child:\n{report}");
    assert_eq!(indent(bgp), indent(filter) + 2, "BGP is not a Filter child:\n{report}");
    for line in [filter, bgp] {
        assert!(line.contains("rows_out=2000"), "fused path row count missing:\n{report}");
    }
    assert!(group.contains("rows_out=1"), "grouped row count missing:\n{report}");
    assert!(phase(&report, "group_us=") > 0, "flat COUNT group time was missing from request capture:\n{report}");
}

#[test]
fn failed_bgp_restores_phase_depth_for_the_next_explain() {
    let data = (0..5_000).map(|n| format!("<urn:s{n}> <urn:p> \"{n}\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n")).collect::<String>();
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let budget = MemoryBudget::new(1);
    let options = Options { memory_budget: Some(&budget), ..Default::default() };
    let stopped = triplelight::exec::plan_trace::explain(&snapshot, "SELECT ?s WHERE { ?s <urn:p> ?n }", &options);
    assert_eq!(stopped.unwrap_err().kind, QueryErrorKind::ResourceLimit);
    let report = triplelight::exec::plan_trace::explain(&snapshot, "SELECT ?s WHERE { ?s <urn:p> ?n FILTER(?n > 2500) }", &Default::default()).unwrap();
    assert!(phase(&report, "bgp_us=") > 0, "stale BGP depth suppressed the next capture:\n{report}");
    assert_eq!(phase(&report, "filter_us="), 0, "{report}");
}

#[test]
fn repeated_optional_child_is_folded_by_algebra_identity() {
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(b"<urn:s> <urn:p> <urn:o> .\n".as_slice()).unwrap();
    let values = std::iter::repeat_n("<urn:s>", 1_000).collect::<Vec<_>>().join(" ");
    // A variable predicate still evaluates once per incoming binding.
    // A fixed edge is probed in a batch. Both must account for every
    // duplicate input in one operator node in the observed plan.
    for (predicate, calls) in [("?p", 1_000), ("<urn:p>", 1)] {
        let query = format!("SELECT ?s ?o WHERE {{ VALUES ?s {{ {values} }} OPTIONAL {{ ?s {predicate} ?o }} }}");
        let report = triplelight::exec::plan_trace::explain(&snapshot, &query, &Default::default()).unwrap();
        let expected = format!("BGP patterns=1 calls={calls} bindings_in=1000 rows_out=1000 ");
        assert_eq!(report.matches(&expected).count(), 1, "{report}");
        assert!(!report.contains("Operator tree truncated."), "{report}");
    }
}

#[test]
fn operator_tree_is_bounded_without_stopping_the_query() {
    let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let arms = (0..520).map(|n| format!("{{ VALUES ?x {{ {n} }} }}")).collect::<Vec<_>>().join(" UNION ");
    let report = triplelight::exec::plan_trace::explain(&snapshot, &format!("SELECT ?x WHERE {{ {arms} }}"), &Default::default()).unwrap();
    assert!(report.contains("Operator tree truncated."), "{report}");
    assert!(report.len() < 2 * 256 * 1024, "bounded report grew to {} bytes", report.len());
}

#[test]
fn explain_separates_tail_choice_and_storage_admission() {
    // Process controls are cached. Keep each arm isolated from all other tests.
    const CHILD: &str = "TL_TEST_TAIL_EXPLAIN";
    if let Ok(expected) = std::env::var(CHILD) {
        let data = b"<urn:s> <urn:p> <urn:a> .\n<urn:s> <urn:q> <urn:b> .\n<urn:s> <urn:r> <urn:c> .\n";
        let snapshot = triplelight::storage::MemorySnapshot::from_ntriples(data.as_slice()).unwrap();
        // Three fixed lists bypass the tiny two-input shortcut. This backend
        // has no profile and declines the optional tail reader.
        let query = "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:p> <urn:a> . ?s <urn:q> <urn:b> . ?s <urn:r> <urn:c> }";
        let report = triplelight::exec::plan_trace::explain(&snapshot, query, &Default::default()).unwrap();
        assert!(report.contains("strategy=count-star"), "{report}");
        assert_eq!(report.matches("physical intersection ").count(), 1, "{report}");
        assert!(report.contains(&expected), "{report}");
        assert!(report.contains("physical fallback operator=tail-count kernel=scan-seek matches=1"), "{report}");
        assert!(!report.contains("private-control"), "{report}");
        return;
    }
    for (raw, choice, status) in [
        (None, "request=unset selected=inherited", "declined"),
        (Some("private-control"), "request=unrecognized selected=inherited", "declined"),
        (Some("cursor"), "request=cursor selected=Cursor reason=Forced", "skipped"),
        (Some("packed"), "request=packed selected=Packed reason=Forced", "declined"),
        (Some("auto"), "request=auto selected=Cursor reason=MissingProfile", "skipped"),
    ] {
        let mut test = std::process::Command::new(std::env::current_exe().unwrap());
        test.args(["--exact", "explain_separates_tail_choice_and_storage_admission"])
            .env_remove("TL_REPR_INTERSECT")
            .env_remove("TL_REPR_LOG")
            .env_remove("TL_FACTOR_COUNT")
            .env(CHILD, format!("{choice} prices=none arms=3 output=count reader={status} next=caller"));
        if let Some(value) = raw {
            test.env("TL_REPR_INTERSECT", value);
        }
        let result = test.output().unwrap();
        assert!(result.status.success(), "{choice}: {result:?}");
        assert!(String::from_utf8_lossy(&result.stdout).contains("1 passed"), "{result:?}");
    }
}
