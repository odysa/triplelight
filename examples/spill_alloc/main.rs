//! Single-query allocation diagnostic. Run with bench.vldb.spill.reuse_run.
//! No time samples are taken and the normal binary has no counter hooks.
mod allocator;

use std::fs;
use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, QueryResult, query_with};
use triplelight::storage::MemorySnapshot;

struct Fixture {
    query: String,
    columns: &'static [&'static str],
    expected: Vec<Vec<&'static str>>,
}

fn fixture(case: &str) -> Fixture {
    let other = "(<urn:k> <urn:other>) ";
    let unbound = "(<urn:k> UNDEF) ";
    let few = r#"(<urn:k> "small"@en) (<urn:k> <urn:value>) (<urn:k> "small"@en)"#;
    let batch = || [r#""small"@en"#, "<urn:value>", r#""small"@en"#].map(|v| vec!["<urn:k>", v]);
    let (left, right, expected) = match case {
        "left" => (
            other.repeat(4096) + unbound,
            few.to_owned(),
            batch().to_vec(),
        ),
        "right" => (
            few.to_owned(),
            other.repeat(4096) + unbound,
            batch().to_vec(),
        ),
        "first" => (
            unbound.to_owned() + &other.repeat(4096),
            few.to_owned(),
            batch().to_vec(),
        ),
        "mixed" => (
            (unbound.to_owned() + &other.repeat(255)).repeat(16),
            few.to_owned(),
            (0..16).flat_map(|_| batch()).collect(),
        ),
        // Neither trailing column is always bound on the left. At least
        // one of them disagrees with every right row on every attempt.
        "miss" => (
            "(<urn:k> <urn:x> UNDEF) (<urn:k> UNDEF <urn:x>) ".repeat(2048)
                + "(<urn:k> <urn:x> UNDEF)",
            "(<urn:k> <urn:y> <urn:y>) ".repeat(3),
            vec![],
        ),
        "dense" => (
            unbound.repeat(48),
            "(<urn:k> <urn:value>) ".repeat(48),
            vec![vec!["<urn:k>", "<urn:value>"]; 2304],
        ),
        _ => panic!("unknown allocation fixture"),
    };
    let columns: &[_] = if case == "miss" {
        &["k", "v", "z"]
    } else {
        &["k", "v"]
    };
    let vars = format!("?{}", columns.join(" ?"));
    let query = format!(
        "SELECT {vars} WHERE {{ VALUES ({vars}) {{ {left} }} \
            {{ SELECT {vars} WHERE {{ VALUES ({vars}) {{ {right} }} }} }} }}"
    );
    Fixture {
        query,
        columns,
        expected,
    }
}

impl Fixture {
    fn check(&self, snapshot: &MemorySnapshot, answer: QueryResult, raw: bool) -> (usize, bool) {
        let result = match (answer, raw) {
            (QueryResult::Ids(ids), true) => ids.decode(snapshot),
            (q @ QueryResult::Solutions { .. }, false) => q,
            _ => return (0, false),
        };
        let QueryResult::Solutions { vars, rows } = result else {
            return (0, false);
        };
        let correct =
            vars.iter()
                .map(|v| v.as_str())
                .eq(self.columns.iter().copied())
                && rows.len() == self.expected.len()
                && rows.iter().zip(&self.expected).all(|(actual, expected)| {
                    actual.len() == expected.len()
                        && actual.iter().zip(expected).all(|(term, text)| {
                            term.as_ref().is_some_and(|t| t.to_string() == *text)
                        })
                });
        (rows.len(), correct)
    }
}

fn bit(value: &str) -> bool {
    match value {
        "0" => false,
        "1" => true,
        _ => panic!("expected zero or one"),
    }
}

fn main() {
    let [case, codec, ids, decode, merge]: [String; 5] = std::env::args()
        .skip(1)
        .collect::<Vec<_>>()
        .try_into()
        .expect("case codec ids decode merge");
    let fixture = fixture(&case);
    let snapshot = MemorySnapshot::from_ntriples(std::io::empty()).unwrap();
    let dir = std::env::temp_dir().join(format!("tl-spill-alloc-{:010}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let budget = MemoryBudget::new(1 << 20)
        .with_scratch_dir(&dir)
        .with_spill_rows(1)
        .with_streaming_join_scratch(bit(&decode), bit(&merge))
        .with_accounting();
    let budget = match codec.as_str() {
        "raw" => budget,
        "typed" => budget.with_inline_packed_spills(),
        _ => panic!("expected raw or typed"),
    };
    let raw_ids = bit(&ids);
    let options = Options {
        memory_budget: Some(&budget),
        raw_ids,
        ..Options::default()
    };

    let (answer, calls, bytes, resizes) =
        allocator::measure(|| query_with(&snapshot, &fixture.query, &options));

    // Reading the counters, decoding an ID answer and comparing terms are
    // outside the measured call. Owned answers decode inside query_with.
    let (status, rows, correct) = match answer {
        Ok(result) => {
            let (rows, correct) = fixture.check(&snapshot, result, raw_ids);
            ("ok", rows, correct)
        }
        Err(e) => (
            match e.kind {
                QueryErrorKind::ResourceLimit => "limit",
                QueryErrorKind::Storage => "storage",
                _ => "error",
            },
            0,
            false,
        ),
    };
    let report = budget.report().unwrap();
    let clean = fs::remove_dir(&dir).is_ok()
        && !report.saturated
        && report.reserved_bytes == 0
        && report.live_spill_bytes == 0
        && report.cleanup_failures == 0;
    let valid = report.refusals == 0
        && report.spill_bytes > 0
        && report.peak_spill_bytes == report.spill_bytes
        && report.peak_reserved_bytes <= budget.limit()
        && report.aborted_spill_bytes == 0;
    println!(
        "{case}\t{codec}\t{ids}\t{decode}\t{merge}\t{status}\t{rows}\t{calls}\t{bytes}\t{resizes}\t{}\t{}\t{}\t{}\t{}\t{}",
        report.peak_reserved_bytes,
        report.spill_bytes,
        report.materialized_rows,
        u8::from(correct),
        u8::from(clean),
        u8::from(valid)
    );
    if !(correct && clean && valid) {
        std::process::exit(1);
    }
}
