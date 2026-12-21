use super::common::{BAG, BOUND, COUNT, Fixture, LONG, QUERIES, bag};
use bridge::{Bridge, Limits, run_ids};
use serde_json::Value;
use std::{io::BufRead, time::Duration};

const LIMITS: Limits = Limits {
    timeout: Duration::from_secs(30),
    memory_bytes: 32 << 20,
    max_rows: 100,
    max_bytes: 1 << 20,
};

fn wire(bridge: &Bridge, queries: &[&str], limits: Limits) -> Vec<u8> {
    let mut output = Vec::new();
    run_ids(bridge, &limits, queries.join("\n").as_bytes(), &mut output).unwrap();
    output
}

fn expect(input: &mut &[u8], status: &str, count: usize) -> Option<Value> {
    let mut header = String::new();
    input.read_line(&mut header).unwrap();
    let fields: Vec<_> = header.split_whitespace().collect();
    assert_eq!(fields.len(), 4);
    assert_eq!(fields[0], status, "{header}");
    fields[1].parse::<u128>().unwrap();
    assert_eq!(fields[2].parse::<usize>().unwrap(), count);
    let n = fields[3].parse().unwrap();
    if status != "ok" {
        assert_eq!(n, 0);
        return None;
    }
    let (body, tail) = input.split_at(n);
    *input = tail;
    Some(bag(serde_json::from_slice(body).unwrap()))
}

#[test]
fn embedded_replies_have_exact_lengths_even_after_errors() {
    let fixture = Fixture::new();
    let bridge = fixture.open(None);
    let mut queries = vec!["SELECT ?broken WHERE {", LONG, "ASK {}", BAG, COUNT, BOUND];
    queries.extend(QUERIES.iter().filter(|q| q.starts_with("SELECT")));
    let wire = wire(&bridge, &queries, LIMITS);
    let mut input = wire.strip_prefix(b"ready 8219\n").unwrap();
    expect(&mut input, "syntax", 0);
    expect(&mut input, "oversized_rows", 8201);
    expect(&mut input, "unexpected_result", 0);
    for q in &queries[3..] {
        let target = &fixture.expected[QUERIES.iter().position(|s| s == q).unwrap()];
        let n = target["results"]["bindings"].as_array().unwrap().len();
        assert_eq!(expect(&mut input, "ok", n).as_ref(), Some(target), "{q}");
    }
    assert!(input.is_empty());
}

#[test]
fn oversized_bytes_and_timeouts_have_no_answer_prefix() {
    let fixture = Fixture::new();
    let bridge = fixture.open(None);
    let raw = wire(
        &bridge,
        &[BAG, COUNT],
        Limits {
            max_bytes: 250,
            ..LIMITS
        },
    );
    let mut input = raw.strip_prefix(b"ready 8219\n").unwrap();
    expect(&mut input, "oversized_bytes", 6);
    assert_eq!(expect(&mut input, "ok", 1).unwrap(), fixture.expected[1]);
    assert!(input.is_empty());
    let raw = wire(
        &bridge,
        &[LONG],
        Limits {
            timeout: Duration::ZERO,
            ..LIMITS
        },
    );
    let mut input = raw.strip_prefix(b"ready 8219\n").unwrap();
    expect(&mut input, "timeout", 0);
    assert!(input.is_empty());
    let mut output = Vec::new();
    assert!(
        run_ids(
            &bridge,
            &Limits {
                timeout: Duration::MAX,
                ..LIMITS
            },
            BAG.as_bytes(),
            &mut output
        )
        .is_err()
    );
    assert!(output.is_empty());
}

#[test]
fn work_trace_keeps_baseline_and_oversized_reads() {
    let fixture = Fixture::new();
    let bridge = fixture.open(None);
    let mut trace = Vec::new();
    let mut output = Vec::new();
    bridge::run_ids_measured(
        &bridge,
        &LIMITS,
        [LONG, "SELECT ?x WHERE {", BOUND].join("\n").as_bytes(),
        &mut output,
        &mut trace,
    )
    .unwrap();
    let mut input = output.strip_prefix(b"ready 8219\n").unwrap();
    expect(&mut input, "oversized_rows", 8201);
    expect(&mut input, "syntax", 0);
    expect(&mut input, "ok", 4);
    let records: Vec<Value> = trace
        .lines()
        .map(|line| serde_json::from_str(&line.unwrap()).unwrap())
        .collect();
    assert_eq!(records.len(), 4);
    for (i, r) in records.iter().enumerate() {
        assert_eq!(r["request"], i);
        assert_eq!(r["startup"]["decoded"], 8219);
        assert_eq!(r["metered"], true);
        assert_eq!(r["malformed"], 0);
    }
    let decoded = |i: usize| records[i]["traffic"]["decoded"].as_u64().unwrap();
    assert_eq!(decoded(0), 0);
    assert!(decoded(1) > 0);
    assert_eq!(decoded(2), decoded(1));
    assert!(decoded(3) > decoded(2));
}

#[test]
fn owned_clock_uses_the_regular_typed_materialization_path() {
    let fixture = Fixture::new();
    let bridge = fixture.open(None);
    let mut queries = vec!["SELECT ?broken WHERE {", LONG, "ASK {}"];
    queries.extend(QUERIES.iter().filter(|q| q.starts_with("SELECT")));
    let mut output = Vec::new();
    bridge::run_owned(&bridge, &LIMITS, queries.join("\n").as_bytes(), &mut output).unwrap();
    let mut input = output.strip_prefix(b"ready 8219\n").unwrap();
    expect(&mut input, "syntax", 0);
    expect(&mut input, "oversized_rows", 8201);
    expect(&mut input, "unexpected_result", 0);
    for q in &queries[3..] {
        let target = &fixture.expected[QUERIES.iter().position(|s| s == q).unwrap()];
        let n = target["results"]["bindings"].as_array().unwrap().len();
        assert_eq!(expect(&mut input, "ok", n).as_ref(), Some(target), "{q}");
    }
    assert!(input.is_empty());
    output.clear();
    let mut trace = Vec::new();
    bridge::run_owned_measured(
        &bridge,
        &Limits {
            max_bytes: 250,
            ..LIMITS
        },
        [BAG, COUNT].join("\n").as_bytes(),
        &mut output,
        &mut trace,
    )
    .unwrap();
    let mut input = output.strip_prefix(b"ready 8219\n").unwrap();
    expect(&mut input, "oversized_bytes", 6);
    assert_eq!(expect(&mut input, "ok", 1).unwrap(), fixture.expected[1]);
    assert!(input.is_empty());
    let records: Vec<Value> = trace
        .lines()
        .map(|line| serde_json::from_str(&line.unwrap()).unwrap())
        .collect();
    assert_eq!(records.len(), 3);
    assert!(records.iter().all(|r| r["mode"] == "owned"));
}
