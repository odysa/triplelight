use super::*;
use contract::Cell;
const LAYOUTS: [&str; 5] = ["stars", "forward", "reverse", "dual-stars", "smallest"];

fn oracle(db: &Facts, [p, q, r]: [u64; 3]) -> u128 {
    let edges = |v| db.get(&v).map(Vec::as_slice).unwrap_or(&[]);
    let mut n = 0;
    for &(x, y) in edges(p) {
        for &(yy, z) in edges(q) {
            if y == yy && edges(r).contains(&(z, x)) {
                n += 1
            }
        }
    }
    n
}

fn roundtrip(db: &Facts, layout: &str) -> Image {
    let data = Image::build(db, layout).unwrap().pack();
    let img = Image::read(&data).unwrap();
    img.check_grouping().unwrap();
    assert_eq!(data, img.pack());
    img
}

fn verify_count(img: &Image, q: [u64; 3], n: u128) {
    let (a, s) = overlap::factors(img, q).unwrap();
    assert!(s.products <= s.memberships);
    for peel in [false, true] {
        assert_eq!(contract::count(&a, peel).0, n)
    }
}

#[test]
fn exhaustive_three_predicates() {
    let query = [3, 4, 5];
    for mask in 0..4096usize {
        let mut f = Facts::new();
        for e in 0..12 {
            if mask & (1 << e) != 0 {
                f.entry(query[e / 4])
                    .or_default()
                    .push(((e / 2 % 2) as u64, (e % 2) as u64));
            }
        }
        let result = oracle(&f, query);
        assert_eq!(contract::count(&flat(&f, query), false).0, result);
        for layout in LAYOUTS {
            let img = roundtrip(&f, layout);
            verify_count(&img, query, result);
            if layout == "forward" {
                for q in [[3, 3, 3], [4, 3, 4], [5, 5, 3], [0, 3, 4]] {
                    verify_count(&img, q, oracle(&f, q));
                }
            }
        }
    }
}

fn fixture() -> Facts {
    let mut f = Facts::new();
    let terms = [0, 1, 2, 101, 102, u64::MAX - 1, u64::MAX];
    for (p, &pred) in terms.iter().enumerate() {
        for (s, &subj) in terms.iter().enumerate() {
            for (o, &obj) in terms.iter().enumerate() {
                if ((p + 1) * (o % 4) + s % 3) % 5 < 3 {
                    f.entry(pred).or_default().push((subj, obj));
                }
            }
        }
    }
    f
}

#[test]
fn all_orders_and_both_ends_of_the_id_space() {
    let f = fixture();
    for layout in LAYOUTS {
        let img = roundtrip(&f, layout);
        for order in scan::ORDERS {
            let mut rows = Vec::new();
            for (&p, a) in &f {
                for &(s, o) in a {
                    let mut t = [0; 3];
                    for (i, k) in order.bytes().enumerate() {
                        t[i] = match k {
                            b'S' => s,
                            b'P' => p,
                            _ => o,
                        };
                    }
                    rows.push(t);
                }
            }
            rows.sort_unstable();
            let mut probes = std::collections::BTreeSet::new();
            for row in rows.iter().chain(&[[4, 5, 9], [101, 9, 0], [101, 102, 9]]) {
                for k in 0..=3 {
                    probes.insert(&row[..k]);
                }
            }
            for pre in probes {
                let expected: Vec<_> = rows
                    .iter()
                    .filter(|r| r.starts_with(pre))
                    .copied()
                    .collect();
                let mut found = Vec::new();
                let traffic = scan::walk(&img, order, pre, |r| {
                    found.push(r);
                    Ok(())
                })
                .unwrap();
                assert_eq!(found, expected, "{order} {layout} {pre:?}");
                assert_eq!(traffic.rows, expected.len() as u64);
            }
        }
    }
}

#[test]
fn refuse_truncated_and_trailing_data() {
    let mut data = Image::build(&fixture(), "reverse").unwrap().pack();
    for n in 0..data.len() {
        assert!(Image::read(&data[..n]).is_err())
    }
    data.push(0);
    assert!(Image::read(&data).is_err());
}

#[test]
fn split_and_residual_on_all_ternary_matrices() {
    fn mat(mut code: u32) -> Vec<Cell> {
        let mut out = Vec::new();
        for i in 0..4 {
            let w = (code % 3) as u64;
            if w > 0 {
                out.push(Cell(i / 2, i % 2, w))
            }
            code /= 3;
        }
        out
    }
    let pool: Vec<_> = (0..81).map(mat).collect();
    for a in &pool {
        for b in &pool {
            for c in &pool {
                let mut direct = 0;
                for x in a {
                    for y in b {
                        for z in c {
                            if x.1 == y.0 && y.1 == z.0 && z.1 == x.0 {
                                direct += x.2 as u128 * y.2 as u128 * z.2 as u128;
                            }
                        }
                    }
                }
                let t = [a.clone(), b.clone(), c.clone()];
                assert_eq!(contract::count(&t, false).0, direct);
                assert_eq!(contract::count(&t, true).0, direct);
                assert_eq!(contract::run(&t, true, true).0, direct);
            }
        }
    }
}

#[test]
fn regular_matrices_with_different_multiplicity_structure() {
    let k = 17;
    for t in 0..=2u64 {
        let mut m = Vec::new();
        for a in 0..k {
            for b in 0..k {
                let w = 2 + t * u64::from(b == (a + 1) % k) - t * u64::from(b == a);
                if w != 0 {
                    m.push(Cell(a, b, w));
                }
            }
        }
        let (n, s) = contract::count(&[m.clone(), m.clone(), m], true);
        assert_eq!(n, (8 * k * k * k - k * t * t * t) as u128);
        if t == 0 {
            assert_eq!(s.removed, k as usize * k as usize);
            assert_eq!(s.residual_terms, 0)
        }
        if t == 2 {
            assert_eq!(s.cuts, 0)
        }
    }
    let n = u32::MAX as u64;
    let a = [
        vec![Cell(2, 3, n)],
        vec![Cell(3, 4, n)],
        vec![Cell(4, 2, n)],
    ];
    assert_eq!(contract::count(&a, true).0, (n as u128).pow(3));
}

#[test]
fn mixed_ownership_declines_before_large_cross_product() {
    let mut f = Facts::new();
    f.insert(1, (0..32).map(|s| (s, 0)).collect());
    f.insert(2, (0..32).map(|o| (0, o)).collect());
    f.insert(3, vec![(0, 0)]);
    // Simulate a poor mixed choice by packing two selected directions.
    let mut bytes = Vec::new();
    for (i, mode) in ["stars", "dual-stars", "stars"].iter().enumerate() {
        let mut part = Facts::new();
        let p = i as u64 + 1;
        part.insert(p, f[&p].clone());
        let src = Image::build(&part, mode).unwrap().pack();
        if i == 0 {
            bytes.extend_from_slice(&src[..8]);
            packed::put(&mut bytes, 3);
            packed::put(&mut bytes, 65);
        }
        bytes.extend_from_slice(&src[24..]);
    }
    let mixed = Image::read(&bytes).unwrap();
    assert!(overlap::factors(&mixed, [1, 2, 3]).is_err());
    verify_count(&roundtrip(&f, "forward"), [1, 2, 3], 1);
}

#[test]
fn enumerate_with_projection_multiplicities() {
    let f = fixture();
    for layout in ["stars", "forward", "reverse", "dual-stars"] {
        let image = roundtrip(&f, layout);
        for p in f.keys() {
            for q in f.keys() {
                for r in f.keys() {
                    let query = [*p, *q, *r];
                    let mut direct = Vec::new();
                    for &(x, y) in &f[p] {
                        for &(v, z) in &f[q] {
                            if v == y && f[r].contains(&(z, x)) {
                                direct.push([x, y, z]);
                            }
                        }
                    }
                    let mut out = Vec::new();
                    let cap = direct.len() as u64;
                    let n = overlap::emit(&image, query, cap, |t| {
                        out.push(t);
                        Ok(())
                    })
                    .unwrap();
                    assert_eq!(n, cap);
                    out.sort_unstable();
                    assert_eq!(out, direct);
                    if cap > 0 {
                        let err = overlap::emit(&image, query, cap - 1, |_| panic!("early output"));
                        assert!(err.is_err());
                    }
                }
            }
        }
    }
}

#[test]
fn reversing_one_local_factor_can_open_the_cycle() {
    let k = 8u64;
    let mut w = Vec::new();
    for i in 0..k {
        for j in 0..k {
            let weight = if i < k - 2 {
                2
            } else {
                4 * u64::from(i % 2 == j % 2)
            };
            if weight > 0 {
                w.push(Cell(j, i, weight))
            }
        }
    }
    w.sort_unstable();
    let cycle = [w.clone(), w.clone(), w];
    let (n, a) = contract::run(&cycle, true, false);
    let (m, b) = contract::run(&cycle, true, true);
    assert_eq!(n, (2 * k as u128).pow(3) + 64);
    assert_eq!(n, m);
    assert_eq!(a.cuts, 0);
    assert_eq!(b.cuts, 3);
    assert_eq!(a.residual_terms, (k - 1).pow(3) + 1);
    assert_eq!(b.residual_terms, 2);
}

fn test_view(db: &Facts, image: &Image, ps: [u64; 2], mode: &str) {
    let subject = |t: &(u64, u64), object: bool| if object { (t.1, t.0) } else { *t };
    let mut expected = Vec::new();
    for a in db.get(&ps[0]).into_iter().flatten() {
        let (c, l) = subject(a, mode != "out_star");
        for b in db.get(&ps[1]).into_iter().flatten() {
            let (d, r) = subject(b, mode == "in_star");
            if c == d {
                expected.push([l, c, r])
            }
        }
    }
    expected.sort_unstable_by_key(|&[l, c, r]| [c, l, r]);
    let query = pair::Question::new(image, pair::Shape::parse(mode).unwrap(), ps);
    let view = query.view().unwrap();
    let n = expected.len() as u64;
    for quick in [true, false] {
        assert_eq!(query.count(quick).answer, n)
    }
    assert_eq!(view.stats().answer, n);
    let mut restored = Vec::new();
    let mut data = Vec::new();
    view.certificate(|u| {
        data.push(u);
        Ok(())
    })
    .unwrap();
    let mut s = data.as_slice();
    let mut last = None;
    while !s.is_empty() {
        let [term, l, r, z]: [u64; 4] = s[..4].try_into().unwrap();
        assert!(last.is_none_or(|t| t < term));
        last = Some(term);
        assert!(l > 0 && r > 0 && z == 0);
        let a = &s[4..4 + l as usize];
        let b = &s[4 + l as usize..4 + (l + r) as usize];
        for v in [a, b] {
            assert!(v.windows(2).all(|w| w[0] < w[1]))
        }
        for &x in a {
            for &y in b {
                restored.push([x, term, y])
            }
        }
        s = &s[4 + (l + r) as usize..];
    }
    assert_eq!(restored, expected);
    for offset in [0, 1, n / 2, n.saturating_sub(1), n, n + 1, u64::MAX] {
        for limit in [0, 1, 3, u64::MAX] {
            let mut got = Vec::new();
            let (num, _) = view
                .page(offset, limit, |row| {
                    got.push(row);
                    Ok(())
                })
                .unwrap();
            assert_eq!(num, got.len() as u64);
            assert_eq!(
                got,
                &expected[offset.min(n) as usize..offset.saturating_add(limit).min(n) as usize]
            );
        }
    }
}

#[test]
fn all_two_predicate_answers() {
    for bits in 0..256u64 {
        let mut db = Facts::new();
        for i in 0..8 {
            if bits & (1 << i) != 0 {
                db.entry(i / 4)
                    .or_default()
                    .push(((i / 2 % 2) * u64::MAX, (i % 2) * u64::MAX));
            }
        }
        for layout in LAYOUTS {
            let img = roundtrip(&db, layout);
            for shape in ["path", "in_star", "out_star"] {
                for p in 0..2 {
                    for q in 0..2 {
                        test_view(&db, &img, [p, q], shape)
                    }
                }
            }
        }
    }
}

#[test]
fn seek_over_irregular_runs_and_repeated_lists() {
    let mut db = Facts::new();
    for s in 0..63u64 {
        for o in 0..37u64 {
            for p in 0..2 {
                if (s % 11 + o + 3 * p) % 7 == 0 || o == p || (s > 60 && o == 1) {
                    db.entry(p).or_default().push((s * 3, o * 2));
                }
            }
        }
    }
    for layout in LAYOUTS {
        let img = roundtrip(&db, layout);
        for shape in ["path", "in_star", "out_star"] {
            for ps in [[0, 1], [0, 0], [1, 0], [1, 7]] {
                test_view(&db, &img, ps, shape)
            }
        }
    }
}

#[test]
fn jumping_to_last_answer_above_u32() {
    let n = 65_537;
    let db = Facts::from([(0, (0..n).map(|s| (s, u64::MAX)).collect())]);
    for mode in LAYOUTS {
        let img = roundtrip(&db, mode);
        let view = pair::Question::new(&img, pair::Shape::Reverse, [0, 0])
            .view()
            .unwrap();
        assert_eq!(view.stats().answer, n * n);
        assert_eq!(view.stats().centers, 1);
        assert!(view.allocated() < 1024);
        assert_eq!(
            view.page(n * n - 1, u64::MAX, |row| {
                assert_eq!(row, [n - 1, u64::MAX, n - 1]);
                Ok(())
            })
            .unwrap()
            .0,
            1
        );
    }
}

#[test]
fn weighted_ring_is_not_an_untyped_butterfly() {
    for mask in 0..65536usize {
        let mut links: [Vec<Cell>; 4] = Default::default();
        let mut a = [[[0u128; 2]; 2]; 4];
        for i in 0..16 {
            if mask & (1 << i) != 0 {
                let (p, l, r) = (i / 4, (i / 2) % 2, i % 2);
                let weight = (1 + i % 5) as u64;
                links[p].push(Cell(l as u64, r as u64, weight));
                a[p][l][r] = weight as u128;
            }
        }
        let mut expected = 0;
        for assignment in 0..16usize {
            let v = |j: usize| (assignment >> j) & 1usize;
            expected += (0..4).map(|j| a[j][v(j)][v((j + 1) % 4)]).product::<u128>();
        }
        let graph = ring::Ring::new(&links);
        for name in ["degree", "local", "even", "odd", "best", "sweep", "near-3"] {
            let plan = graph.plan(name).unwrap();
            let got = graph.count(&plan).unwrap();
            assert_eq!(got.answer, expected);
            assert!(got.correction <= expected);
            if name == "local" {
                assert!(plan.cost <= plan.charge)
            }
        }
    }
}
#[test]
fn retained_term_preserves_every_result() {
    for mask in 0..4096usize {
        let mut db = Facts::new();
        let q = [1, 2, 3];
        for i in 0..12 {
            if mask & (1 << i) != 0 {
                db.entry(q[i / 4])
                    .or_default()
                    .push((((i / 2) % 2) as u64, (i % 2) as u64));
            }
        }
        let mut direct = Vec::new();
        if db.len() == 3 {
            for &(x, y) in &db[&1] {
                for &(v, z) in &db[&2] {
                    if y == v && db[&3].contains(&(z, x)) {
                        direct.push([x, y, z])
                    }
                }
            }
        }
        for policy in [
            "stars",
            "reverse",
            "smallest",
            if db.len() == 3 { "pick-211" } else { "forward" },
        ] {
            let img = roundtrip(&db, policy);
            let prep = reduce::Cycle::prepare(&img, q, None, true).unwrap();
            assert!(prep.stats.volume <= prep.stats.incidences);
            let ring = ring::Ring::new(&prep.edges);
            for mode in ["local", "degree", "near-4"] {
                let plan = ring.plan(mode).unwrap();
                let mut rows = Vec::new();
                let out = ring
                    .each(&plan, |labels| {
                        prep.expand(labels, |row| {
                            rows.push(row);
                            Ok(())
                        })
                    })
                    .unwrap();
                assert_eq!(out.answer, direct.len() as u128);
                rows.sort_unstable();
                assert_eq!(rows, direct);
            }
        }
    }
}

#[test]
fn budget_rejects_logical_excess_before_large_allocations() {
    let db = Facts::from([(1, (0..4096).map(|x| (x, x)).collect())]);
    let data = Image::build(&db, "stars").unwrap().pack();
    assert_eq!(data.len(), 248);
    let mut lim = Limits {
        rows: 4095,
        bytes: data.len(),
        cells: 4095,
    };
    assert!(Image::admit(&data, lim).is_err());
    lim.rows += 1;
    lim.bytes -= 1;
    assert!(Image::admit(&data, lim).is_err());
    lim.bytes += 1;
    let img = Image::admit(&data, lim).unwrap();
    assert!(reduce::Cycle::prepare(&img, [1; 3], None, false).is_err());
    assert!(overlap::factors(&img, [1; 3]).is_err());
    let q = pair::Question::new(&img, pair::Shape::Star, [1, 1]);
    assert!(q.view().is_err());
    assert_eq!(q.count(true).answer, 4096);
    let empty = Image::admit(&data, Limits { cells: 0, ..lim }).unwrap();
    assert!(scan::walk(&empty, "SPO", &[], |_| panic!("unexpected row")).is_err());
    assert!(Limits::parse(&["--limits", "1", "10", "-2"].map(String::from)).is_err());
    assert!(Limits::parse(&["--limits", "4294967296", "10", "10"].map(String::from)).is_err());
}

#[test]
fn preflight_and_grouping_in_both_directions() {
    for (mode, policy, pairs) in [
        (
            1u64,
            "stars",
            vec![(0, 7), (0, 8), (1, 7), (1, 8), (2, 7), (2, 9)],
        ),
        (
            2,
            "dual-stars",
            vec![(7, 0), (7, 1), (7, 2), (8, 0), (8, 1), (9, 2)],
        ),
    ] {
        let f = Facts::from([(1, pairs)]);
        let original = Image::build(&f, policy).unwrap();
        let mut data = original.pack();
        assert!(original.encode(data.len() - 1).is_err());
        assert_eq!(original.encode(data.len()).unwrap(), data);
        // Relabeling the mode preserves a correct partition, but is
        // not a valid coalescing of equal lists in the claimed mode.
        data[48..56].copy_from_slice(&mode.to_le_bytes());
        let v = Image::read(&data).unwrap();
        assert_eq!(
            v.check_grouping().unwrap_err().to_string(),
            "equal neighborhoods not grouped"
        );
        let v = Image::admit(
            &data,
            Limits {
                cells: 1,
                ..Limits::default()
            },
        )
        .unwrap();
        assert_eq!(
            v.check_grouping().unwrap_err().to_string(),
            "check grouping cell limit"
        );
    }
}

#[test]
fn inverse_damage_rejected_under_all_scratch_policies() {
    let db = Facts::from([(
        7,
        (0..2).flat_map(|i| (0..32).map(move |j| (i, j))).collect(),
    )]);
    let data = Image::write(&db, "stars", packed::Codec::Plain)
        .unwrap()
        .pack();
    // The final plain column is [0,2,..,62,1,3,..,63], packed
    // at six bits. Changing slot one from two to three leaves
    // both extrema, bit width, base and byte length unchanged.
    let begin = data.len() - 48;
    assert_eq!(&data[begin - 8..begin], &6u64.to_le_bytes());
    let mut bad = data.clone();
    bad[begin] ^= 1 << 6;
    for (cells, reason) in [
        (0, "bad membership address"),
        (2, "wrong group permutation"),
        (66, "wrong group permutation"),
    ] {
        let lim = Limits {
            cells,
            ..Limits::default()
        };
        Image::admit(&data, lim).unwrap();
        assert_eq!(Image::admit(&bad, lim).err().unwrap().to_string(), reason);
    }
}
