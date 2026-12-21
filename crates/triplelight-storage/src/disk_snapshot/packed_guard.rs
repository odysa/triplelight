//! One child per immutable choice. At eleven MiB the four-order
//! snapshot can fund all triple orders except PSO.
use super::*;
use crate::{disk_index::set_cache_budget_mb, store::Overlay};
use std::{process::Command, sync::Arc};
use triplelight_rdf::{NamedNode, Triple};

const CHILD: &str = "TL_TEST_OWNERS";

#[test]
fn guard_checks_physical_owners_before_emitting() {
    if let Ok(size) = std::env::var(CHILD) {
        run(size.parse().unwrap());
        return;
    }
    let path = concat!(
        module_path!(),
        "::guard_checks_physical_owners_before_emitting"
    );
    let name = path.split_once("::").unwrap().1;
    for (budget, mode) in [
        (10, "owners"),
        (11, ""),
        (11, "other"),
        (11, "owners"),
        (12, "owners"),
    ] {
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args(["--exact", name, "--nocapture"])
            .env(CHILD, budget.to_string())
            .env("TL_PACKED_TAIL", "stream")
            .env("TL_PACKED_BORROW", "split")
            .env_remove("TL_PACKED_LAYOUT")
            .env_remove("TL_PACKED_FILTER")
            .env_remove("TL_PACKED_MULTI")
            .env_remove("TL_PACKED_GUARD");
        if !mode.is_empty() {
            command.env("TL_PACKED_GUARD", mode);
        }
        let child = command.output().unwrap();
        assert!(
            child.status.success(),
            "cache {budget} {mode} {}",
            String::from_utf8_lossy(&child.stderr)
        );
        assert!(String::from_utf8_lossy(&child.stdout).contains("1 passed"));
    }
}

fn run(budget: usize) {
    set_cache_budget_mb(budget).unwrap();
    let dir = std::env::temp_dir().join(format!("tl-owners-{}", std::process::id()));
    let iri = |x: &str| NamedNode::new(format!("urn:{x}")).unwrap();
    let rows = (0..1024).flat_map(|i| {
        let key = iri(&format!("key{i}"));
        [
            Triple::new(key.clone(), iri("a"), iri("yes")),
            Triple::new(key.clone(), iri("b"), iri("yes")),
            Triple::new(iri("anchor"), iri("c"), key),
        ]
    });
    let source = Overlay::from_base(Arc::new(MemorySnapshot::from_triples(rows)));
    crate::external_build::from_dataset_keeping(&dir, &source, REQUIRED_ORDERS).unwrap();
    let graph = DiskSnapshot::open(&dir).unwrap();
    let id = |x: &str| graph.lookup(&iri(x).into()).unwrap().unwrap();
    let pos = (Perm::Pos, [id("a"), id("yes")]);
    let alias = (Perm::Ops, [id("yes"), id("b")]);
    let spo = (Perm::Spo, [id("anchor"), id("c")]);
    let pso = (Perm::Pso, [id("c"), id("anchor")]);
    let owners = std::env::var("TL_PACKED_GUARD").as_deref() == Ok("owners");
    let has_pos = budget >= 12 || (budget == 11 && owners);
    let live = |order| graph.index(order).packed_live_bytes();
    assert_eq!(live(Perm::Pso), (budget >= 12).then_some(0));
    assert_eq!(live(Perm::Pos), (budget >= 11).then_some(0));
    for (lists, accepted, second) in [
        ([pos, alias], has_pos, Perm::Pos),
        ([spo, pos], has_pos, Perm::Spo),
        ([pos, pso], budget >= 12, Perm::Pso),
        ([pso, pos], budget >= 12, Perm::Pso),
    ] {
        let mut ordered = Vec::new();
        let count = graph
            .intersect_tails(
                &lists,
                &|| assert!(accepted, "work started without every physical owner"),
                Some(&mut |key| {
                    assert!(accepted);
                    if ordered.is_empty() {
                        for order in [Perm::Spo, Perm::Pso, Perm::Pos, Perm::Osp] {
                            assert_eq!(
                                live(order).unwrap_or(0) > 0,
                                order == Perm::Pos || order == second
                            );
                        }
                    }
                    ordered.push(key);
                }),
            )
            .unwrap();
        assert_eq!(count, accepted.then_some(1024));
        assert_eq!(ordered.len(), if accepted { 1024 } else { 0 });
        assert!(ordered.windows(2).all(|w| w[0] < w[1]));
        for (order, keys) in lists {
            assert_eq!(graph.count(order, &keys).unwrap(), 1024);
            let mut expected = Vec::new();
            graph
                .probe(order)
                .visit(&keys, &mut |key| expected.push(key))
                .unwrap();
            assert_eq!(expected.len(), 1024);
            if accepted {
                assert_eq!(ordered, expected);
            }
        }
        assert!(
            Perm::ALL
                .iter()
                .filter_map(|&order| graph.kept(order))
                .all(|idx| idx.packed_live_bytes().unwrap_or(0) == 0)
        );
    }
    fs::remove_dir_all(dir).unwrap();
}
