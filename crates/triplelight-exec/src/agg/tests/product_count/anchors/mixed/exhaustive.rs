//! Every assignment of two binary relations on two vertices.
//! Positive reachability on two vertices needs at most two hops.
use super::*;

fn node(id: usize) -> Term {
    iri(&format!("urn:v{id}"))
}

fn edge(bits: usize, reverse: bool, x: usize, y: usize) -> bool {
    bits & (1 << if reverse { 2 * y + x } else { 2 * x + y }) != 0
}

fn data(p: usize, q: usize) -> MemSnap {
    let mut rows = Vec::new();
    for (relation, bits) in [("urn:p", p), ("urn:q", q)] {
        for i in 0..2 {
            for j in 0..2 {
                if edge(bits, false, i, j) {
                    rows.push((node(i), iri(relation), node(j)));
                }
            }
        }
    }
    MemSnap::new(rows)
}

fn answer(p: usize, q: usize, flags: usize) -> Vec<Vec<Option<Term>>> {
    let prefix = |x, y| edge(p, flags & 1 != 0, x, y);
    let step = |x, y| edge(q, flags & 2 != 0, x, y);
    let direct = |y| edge(if flags & 16 == 0 { p } else { q }, flags & 4 != 0, 0, y);
    let star = flags & 8 == 0;
    let mut rows = Vec::new();
    for x in 0..2 {
        for y in 0..2 {
            if direct(y) {
                for m in 0..2 {
                    let reached =
                        (m == 1 && star) || step(m, 1) || (0..2).any(|v| step(m, v) && step(v, 1));
                    if prefix(x, m) && reached {
                        rows.push(vec![Some(node(x)), Some(node(y))]);
                    }
                }
            }
        }
    }
    rows
}

fn text(flags: usize) -> String {
    let link = |bit: usize| if flags & bit == 0 { "" } else { "^" };
    let op = if flags & 8 == 0 { "*" } else { "+" };
    let tail = if flags & 16 == 0 { "p" } else { "q" };
    format!(
        "?x {}<urn:p>/({}<urn:q>){op} <urn:v1> . <urn:v0> {}<urn:{tail}> ?y",
        link(1),
        link(2),
        link(4)
    )
}

#[test]
#[ignore = "exhaust all binary supports and path orientations"]
fn mixed_product_graphs() {
    const CHILD: &str = "TL_TEST_MIXED_GRAPHS_CHILD";
    if std::env::var_os(CHILD).is_none() {
        let child = Command::new(std::env::current_exe().unwrap())
            .args([
                "--exact",
                std::thread::current().name().unwrap(),
                "--ignored",
                "--nocapture",
            ])
            .env(CHILD, "1")
            .env("TL_FACTOR_ANCHORS", "mixed")
            .env_remove("TL_FACTOR_PRODUCT")
            .status()
            .unwrap();
        assert!(child.success());
        return;
    }
    let mut totals = [0; 4];
    for p in 0..16 {
        for q in 0..16 {
            let snap = data(p, q);
            for flags in 0..32 {
                let body = text(flags);
                let expected = answer(p, q, flags);
                let measured = compare(&snap, &format!("SELECT ?x ?y {{ {body} }}"), true);
                assert_eq!(measured, expected, "{p} {q} {flags}");
                assert_eq!(
                    compare(&snap, &scalar(&body), true),
                    vec![vec![Some(number(expected.len() as u128))]]
                );
                totals[0] += 1;
                totals[1] += usize::from(expected.is_empty());
                totals[2] += usize::from(expected.windows(2).any(|r| r[0] == r[1]));
                totals[3] += expected.len();
            }
        }
    }
    eprintln!("mixed-product exhaustive {totals:?}");
    assert_eq!(totals, [8192, 3396, 1428, 12576]);
}
