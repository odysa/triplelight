//! The hidden occurrences behind projected bridge rows are part of the answer.
use triplelight::exec::{MemoryBudget, Options, QueryResult, plan_trace, query_with};
use triplelight::storage::MemorySnapshot;

fn run(edges: &str, guards: [&str; 3], projection: &str, dispatch: bool) -> Vec<String> {
    let graph = [
        ("a", "g", "s"),
        ("b", "g", "s"),
        ("b", "g", "a"),
        ("a", "p", "k"),
        ("b", "p", "k"),
        ("a", "p", "h"),
        ("h", "p", "k"),
        ("k", "p", "h"),
        ("k", "p", "k"),
        ("x", "q", "k"),
        ("x", "q", "h"),
        ("z", "q", "k"),
        ("z", "q", "a"),
        ("w", "q", "s"),
        ("x", "r", "u"),
        ("x", "r", "v"),
        ("x", "r", "bad"),
        ("z", "r", "v"),
        ("w", "r", "s"),
        ("u", "f", "v"),
        ("v", "f", "u"),
    ];
    let nt: String = graph
        .iter()
        .map(|(a, b, c)| format!("<urn:{a}> <urn:{b}> <urn:{c}> .\n"))
        .collect();
    let graph = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let text = format!(
        "PREFIX : <urn:> SELECT {projection} WHERE {{ {edges} . {} }}",
        guards.join(" . ")
    );
    let budget = MemoryBudget::new(1 << 20);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let (answer, trace) = plan_trace::capture(|| query_with(&graph, &text, &opts).unwrap());
    assert_eq!(budget.used(), 0);
    let hit = trace.join(" ").contains("strategy=anchored-chain");
    let enabled = matches!(
        std::env::var("TL_CRJ_BRIDGE").as_deref(),
        Ok("bits" | "scalar")
    );
    assert_eq!(hit, enabled && dispatch, "{text} {trace:?}");
    let QueryResult::Solutions { rows, .. } = answer else {
        panic!()
    };
    let mut bag: Vec<_> = rows
        .into_iter()
        .map(|row| {
            row.into_iter()
                .map(|v| v.unwrap().to_string().replace("<urn:", "").replace('>', ""))
                .collect::<Vec<_>>()
                .join(" ")
        })
        .collect();
    bag.sort();
    bag
}

const BGP: &str = "?x :q ?k . ?x :r ?m";

#[test]
fn bridge_all_orders_and_directions() {
    let expected = [
        "a h x u", "a h x v", "a k x u", "a k x v", "a k z v", "b h x u", "b h x v", "b k x u",
        "b k x v", "b k z v",
    ];
    for order in [
        [0, 1, 2],
        [2, 1, 0],
        [0, 2, 1],
        [1, 2, 0],
        [1, 0, 2],
        [2, 0, 1],
    ] {
        for guards in [
            ["?t :g+ :s", "?t :p+ ?k", "?m :f+ :v"],
            [":s ^(:g+) ?t", "?k ^(:p+) ?t", ":v ^(:f+) ?m"],
        ] {
            assert_eq!(
                run(BGP, order.map(|i| guards[i]), "?t ?k ?x ?m", true),
                expected
            );
        }
    }
}

#[test]
fn bridge_identities_projection_and_aliases() {
    let guards = ["?t :g* :s", "?t :p* ?k", "?m :f* :v"];
    assert_eq!(
        run("?x :r ?m . ?x :q ?k", guards, "?x", true),
        ["x", "x", "x", "x", "x", "x", "x", "x", "z", "z", "z"]
    );
    assert_eq!(
        run(
            BGP,
            ["?t :none* :s", "?t :none* ?k", "?m :none* :s"],
            "?x",
            true
        ),
        ["w"]
    );
    assert!(
        run(
            BGP,
            ["?t :none* :s", "?t :none+ ?k", "?m :none* :s"],
            "?x",
            true
        )
        .is_empty()
    );
    assert!(
        run(
            "?x :q ?k . ?x :r ?k",
            ["?t :g* :s", "?t :p* ?k", "?k :f* :v"],
            "?x",
            false
        )
        .is_empty()
    );
}
