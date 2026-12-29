use super::super::compact;
use super::*;
use crate::expr::sort::iri_rank::tests::{Dict, id, node};

// Either arm can be the propagation source, independently of key order.
#[test]
fn direction_and_lexical_variants_match_row_sort() {
    let dict = Dict::new(
        (0..17)
            .map(|i| node(&format!("urn:tag-{}", i * 7 % 17)))
            .collect(),
    );
    for flip in [false, true] {
        for swap in [false, true] {
            for desc in 0..16 {
                let fields = if swap { [0, 2, 1, 3] } else { [0, 1, 2, 3] };
                let keys = fields.map(|c| (c, desc & (1 << c) != 0));
                let projection = [2, 0, 3, 1];
                let mut grouped = MaskBuilder::default();
                let mut all = Vec::new();
                for (i, j) in [(0, 5), (0, 1), (2, 5), (4, 2), (2, 6), (1, 2), (3, 0)] {
                    let a = vec![vec![id(4), id(7 + i), UNBOUND, id(6)]; i + 1];
                    let b = vec![vec![id(4), UNBOUND, id(j), UNBOUND]; 2];
                    let mut u = (i, a.as_slice());
                    let mut v = (j, b.as_slice());
                    if flip {
                        std::mem::swap(&mut u, &mut v);
                    }
                    grouped.hit(1, u, v, &keys, &|| {}).unwrap();
                    all.extend(std::iter::repeat_n(
                        vec![id(4), id(7 + i), id(j), id(6)],
                        a.len() * b.len(),
                    ));
                }
                let expected = compact(&dict, &all, &keys, &projection, || {}).unwrap();
                let (n, ids) = grouped.finish(&dict, &keys, &projection, &|| {}).unwrap();
                assert_eq!(n, all.len());
                assert_eq!(ids, expected);
            }
        }
    }
}

#[test]
fn exact_mask_boundary_and_repeated_rows() {
    let dict = Dict::new(
        (0..135)
            .map(|i| node(&format!("urn:tag-{}", i * 7 % 137)))
            .collect(),
    );
    let keys = [(0, false), (1, true)];
    for flip in [false, true] {
        for count in [127, 128, 129] {
            let mut grouped = MaskBuilder::default();
            let mut all = Vec::new();
            for i in 0..2 {
                let a = [vec![id(i), UNBOUND]];
                let b: Vec<_> = (0..count).map(|j| vec![UNBOUND, id(j + 2)]).collect();
                let mut u = (i, a.as_slice());
                let mut v = (0, b.as_slice());
                if flip {
                    std::mem::swap(&mut u, &mut v);
                }
                grouped.hit(1, u, v, &keys, &|| {}).unwrap();
                all.extend((0..count).map(|j| vec![id(i), id(j + 2)]));
            }
            let output = grouped.finish(&dict, &keys, &[1, 0], &|| {});
            if count < 129 {
                assert_eq!(
                    output.unwrap().1,
                    compact(&dict, &all, &keys, &[1, 0], || {}).unwrap()
                );
            } else {
                assert!(output.is_none());
            }
        }
    }
}

#[test]
fn ties_and_shape_changes_decline_before_publication() {
    let dict = Dict::new(
        ["urn:a", "urn:b", "urn:b", "urn:c", "urn:d", "urn:f"]
            .map(node)
            .into(),
    );
    // A tie on the prefix must select exactly one key and one mask.
    for (a, b) in [
        ([1, 2, 5], [3, 4, 0]),
        ([3, 4, 0], [1, 2, 5]),
        ([1, 1, 5], [3, 4, 0]),
    ] {
        let keys = [(0, false), (1, false)];
        let mut grouped = MaskBuilder::default();
        for i in 0..3 {
            let u = [vec![id(a[i]), UNBOUND]];
            let v = [vec![UNBOUND, id(b[i])]];
            grouped.hit(1, (i, &u), (i, &v), &keys, &|| {}).unwrap();
        }
        assert!(grouped.finish(&dict, &keys, &[1, 0], &|| {}).is_none());
    }
    let keys = [(0, false)];
    let a = [vec![id(1)]];
    let b = [vec![UNBOUND]];
    for (part, i, j) in [(2, 1, 0), (1, 0, 0), (1, 128, 0)] {
        let mut plan = MaskBuilder::default();
        plan.hit(1, (0, &a), (0, &b), &keys, &|| {}).unwrap();
        assert!(plan.hit(part, (i, &a), (j, &b), &keys, &|| {}).is_none());
    }
}

#[test]
fn constant_prefix_opens_the_other_direction() {
    let dict = Dict::new(["urn:b", "urn:d", "urn:c"].map(node).into());
    let keys = [(0, false), (1, false)];
    let mut grouped = MaskBuilder::default();
    for i in 0..2 {
        let u = [vec![id(0), UNBOUND]];
        let v = [vec![UNBOUND, id(i + 1)]];
        grouped.hit(1, (i, &u), (i, &v), &keys, &|| {}).unwrap();
    }
    assert_eq!(
        grouped.finish(&dict, &keys, &[1, 0], &|| {}).unwrap(),
        (2, vec![id(2), id(0), id(1), id(0)])
    );
}

// End-to-end activation. Unit tests that call MaskBuilder directly do not
// establish that real parser, planner and consumer agree on arm orientation.
#[test]
fn covered_bridge_orders_iri_bags_in_both_directions() {
    use crate::views::fixture::{MemSnap, iri};
    use crate::{MemoryBudget, Options, QueryResult, query_with};

    const CHILD: &str = "TL_TEST_BRIDGE_COVERED273";
    if std::env::var_os(CHILD).is_none() {
        let name = concat!(
            module_path!(),
            "::covered_bridge_orders_iri_bags_in_both_directions"
        );
        for (group, marker) in [
            ("1", "GROUP253 packed rows=6"),
            ("mask", "GROUP253 mask rows=6"),
        ] {
            let out = std::process::Command::new(std::env::current_exe().unwrap())
                .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
                .env(CHILD, group)
                .env_remove("TL_CRJ")
                .env_remove("TL_TICKET_CONTROL")
                .env_remove("TL_IRI_RANK")
                .env("TL_BRIDGE", "bits-few")
                .env("TL_GROUP_PROJECT", group)
                .env("TL_ORDERED_PROJECT", "1")
                .env("TL_ORDERED_PROJECT_TRACE", "1")
                .env("TL_BRIDGE_TRACE", "1")
                .output()
                .unwrap();
            let stdout = String::from_utf8_lossy(&out.stdout);
            let stderr = String::from_utf8_lossy(&out.stderr);
            assert!(
                out.status.success() && stdout.contains("1 passed"),
                "{group}: {stdout} {stderr}"
            );
            // Exactly the four unrestricted combinations must activate. A
            // bounded request or the explicit no-CSR ablation must decline.
            assert_eq!(stderr.matches(marker).count(), 4, "{group}: {stderr}");
        }
        return;
    }
    let t = |name: &str| iri(&format!("urn:{name}"));
    let store = MemSnap::new(&[
        (t("k"), t("kind"), t("yes")),
        (t("k"), t("left"), t("a0")),
        (t("k"), t("left"), t("a")),
        (t("k"), t("right"), t("z0")),
        (t("k"), t("right"), t("z")),
        (t("k"), t("right"), t("β")),
        (t("a0"), t("tag"), t("t1")),
        (t("a0"), t("tag"), t("t2")),
        (t("a"), t("tag"), t("t3")),
        (t("a0"), t("edge"), t("z")),
        (t("a0"), t("edge"), t("z0")),
        (t("a"), t("edge"), t("z")),
        (t("a"), t("edge"), t("mid")),
        (t("mid"), t("edge"), t("z")),
        (t("mid"), t("edge"), t("β")),
    ]);
    let by_x = [
        ("a", "β"),
        ("a", "z"),
        ("a0", "z0"),
        ("a0", "z0"),
        ("a0", "z"),
        ("a0", "z"),
    ];
    let by_y = [
        ("a0", "z"),
        ("a0", "z"),
        ("a", "z"),
        ("a0", "z0"),
        ("a0", "z0"),
        ("a", "β"),
    ];
    for path in ["?x :edge+ ?y", "?y ^(:edge+) ?x"] {
        for (keys, order) in [("?x DESC(?y)", by_x), ("?y DESC(?x)", by_y)] {
            let text = format!(
                "PREFIX : <urn:> SELECT ?x ?y WHERE {{
                ?k :kind :yes ; :left ?x ; :right ?y .
                ?x :tag ?hidden . {path} .
            }} ORDER BY {keys}"
            );
            let expected = order.map(|(x, y)| vec![Some(t(x)), Some(t(y))]);
            let budget = MemoryBudget::new(8 << 20);
            for (csr_paths, memory_budget) in [(true, None), (true, Some(&budget)), (false, None)] {
                let opts = Options {
                    raw_ids: true,
                    csr_paths,
                    memory_budget,
                    ..Options::default()
                };
                let QueryResult::Ids(ids) = query_with(&store, &text, &opts).unwrap() else {
                    panic!("expected raw SELECT")
                };
                let QueryResult::Solutions { rows, .. } = ids.decode(&store) else {
                    panic!("expected decoded rows")
                };
                assert_eq!(rows.as_slice(), expected.as_slice(), "{text}");
                assert_eq!(budget.used(), 0);
            }
        }
    }
}
#[test]
fn reordered_aliases_decline_while_stable_projection_keeps_ids() {
    let dict = Dict::new(vec![node("urn:x"), node("urn:x"), node("urn:y")]);
    let left = [vec![id(0), UNBOUND], vec![id(1), UNBOUND]];
    let right = [vec![UNBOUND, id(2)]];
    let keys = [(0, false), (1, true)];
    let mut packed = Builder::default();
    let mut masks = MaskBuilder::default();
    packed
        .hit(1, (0, &left), (0, &right), &keys, &|| {})
        .unwrap();
    masks
        .hit(1, (0, &left), (0, &right), &keys, &|| {})
        .unwrap();
    assert!(packed.finish(&dict, &keys, &[0, 1], &|| {}).is_none());
    assert!(masks.finish(&dict, &keys, &[0, 1], &|| {}).is_none());
    let rows = [vec![id(1), id(2)], vec![id(0), id(2)]];
    assert_eq!(
        compact(&dict, &rows, &keys, &[0, 1], || {}),
        Some(vec![id(1), id(2), id(0), id(2)])
    );
}
