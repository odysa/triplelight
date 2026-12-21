use super::*;
use crate::opt::representation::Sweep;

fn run(
    graph: &Triples,
    axes: [&[(TermId, u64)]; 2],
    sweep: Sweep,
    limit: u64,
    expected: Option<u64>,
) -> String {
    let name = format!(
        "tl-contact-{}-{:?}",
        std::process::id(),
        std::thread::current().id()
    );
    let log = std::env::temp_dir().join(name);
    std::fs::File::create_new(&log).unwrap();
    let cfg = Config {
        mode: Mode::Meeting,
        log: Some(log.clone()),
        trace: None,
    };
    let budget = MemoryBudget::new(limit);
    let batch = Crj::new(graph, positive(false), &cfg, Some(&budget), 0, None).unwrap();
    let answer = Weighted::new(axes).unwrap().count(
        graph,
        batch,
        sweep,
        (Strategy::Contact, None),
        None,
        None,
    );
    let line = std::fs::read_to_string(&log).unwrap();
    std::fs::remove_file(log).unwrap();
    assert_eq!(answer, expected, "{line}");
    assert_eq!(budget.used(), 0);
    assert_eq!(line.lines().count(), 1);
    line
}

fn field(line: &str, name: &str) -> u64 {
    let (_, rest) = line.split_once(&format!("\"{name}\":")).unwrap();
    rest.split([',', '}']).next().unwrap().parse().unwrap()
}

fn hub(n: u64, m: u64, expected: u64) {
    let left: Vec<_> = (0..n).map(|i| (TermId(i + 2), 1 + i % 3)).collect();
    let right: Vec<_> = (0..m).map(|j| (TermId(n + j + 2), 1 + j % 5)).collect();
    let edges: Vec<_> = left
        .iter()
        .map(|(s, _)| [s.0, 8, 1])
        .chain(right.iter().map(|(t, _)| [1, 8, t.0]))
        .collect();
    let graph = Triples::new(&edges);
    let line = run(
        &graph,
        [&left, &right],
        Sweep::Row,
        64 << 20,
        Some(expected),
    );
    println!("contact_hub {n} {m} {expected} {line}");
    assert!(line.contains(r#""contact":"certified""#));
    for key in ["events", "edges", "seeks", "contact_events"] {
        assert_eq!(field(&line, key), n + m);
    }
    assert_eq!(field(&line, "pairs"), 0);
    assert_eq!(field(&line, "contact_bulk"), n * m);
    assert_eq!(field(&line, "contact_meet"), n * m);
    assert_eq!(field(&line, "contact_reserved"), n.abs_diff(m));
}

#[test]
fn weighted_hubs_open_each_role_only_once() {
    hub(31, 4, 610);
    hub(4, 31, 637);
}

#[cfg(target_pointer_width = "64")]
#[test]
fn billion_cell_product_stays_within_a_64_mib_query_budget() {
    hub(32768, 32768, 6_442_156_035);
    hub(32768, 4, 655_350);
}

#[test]
fn failed_contact_consumes_prepaid_arrivals_only_once() {
    for m in [2u64, 5, 17, 101] {
        let x = m + 3;
        let left: Vec<_> = (3..=x).map(|i| (TermId(i), 2)).collect();
        let right = [(TermId(2), 5)];
        let mut edges: Vec<_> = (3..x).map(|i| [i, 8, 1]).collect();
        edges.push([1, 8, 2]);
        edges.extend((x..x + m + 2).map(|i| [i, 8, i + 1]));
        let graph = Triples::new(&edges);
        for sweep in [Sweep::Row, Sweep::Column] {
            let line = run(&graph, [&left, &right], sweep, 1 << 20, Some(10 * m));
            println!("contact_trap {m} {sweep:?} {line}");
            assert!(line.contains(r#""contact":"meeting""#));
            assert_eq!(field(&line, "events"), 2 * (2 * m + 3));
            assert_eq!(field(&line, "contact_events"), m + 3);
            assert_eq!(field(&line, "contact_reserved"), m - 1);
            assert_eq!(field(&line, "contact_redeemed"), m - 1);
            assert_eq!(field(&line, "pairs"), m + 1);
            assert_eq!(field(&line, "contact_bulk"), 0);
        }
    }
}

#[test]
fn the_only_ineligible_group_proves_every_unopened_positive() {
    let graph = Triples::new(&[[1, 8, 4], [2, 8, 4]]);
    let left = [(TermId(2), 9), (TermId(1), 3)];
    let right = [(TermId(4), 2)];
    let cfg = Config {
        mode: Mode::Meeting,
        ..paired()
    };
    let batch = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
    let counts = count_product(batch, [2, 1], Strategy::Contact, None, || {
        Some([left.iter().map(|&(x, _)| x).collect(), vec![right[0].0]])
    });
    assert_eq!(counts, Some(2));
}

#[test]
fn refused_contact_drops_every_prefix_and_never_publishes_a_partial_answer() {
    let edges: Vec<_> = (1..=64).map(|i| [i, 8, i + 1]).collect();
    let graph = Triples::new(&edges);
    let axis: Vec<_> = (1..=64).map(|i| (TermId(i), 1)).collect();
    let base = reservation([64; 2], Strategy::Contact, None, Order::Directed).unwrap();
    for limit in [base - 1, base + 2048, base + 65536] {
        let line = run(&graph, [&axis, &axis], Sweep::Column, limit, None);
        assert!(line.contains(r#""contact":"refused""#));
        assert!(line.contains(r#""fallback":true"#));
        assert!(field(&line, "peak_bytes") <= limit);
        assert!(field(&line, "contact_events") <= field(&line, "events"));
        if limit > base {
            assert!(field(&line, "events") > 0)
        }
    }
}
