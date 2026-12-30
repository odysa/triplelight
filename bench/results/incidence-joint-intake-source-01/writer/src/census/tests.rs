use super::*;
use std::collections::BTreeMap;

fn runs(lengths: &[u32]) {
    let subjects = lengths
        .iter()
        .enumerate()
        .flat_map(|(i, &n)| std::iter::repeat_n(i as u32, n as usize))
        .collect::<Vec<_>>();
    let mut next = 0;
    let mut sizes = Vec::new();
    Rows::capture(&subjects).unwrap().visit(|d, r| {
        assert_eq!(r.start, next);
        assert!(d > 0 && !r.is_empty() && r.len() % d as usize == 0);
        sizes.extend(std::iter::repeat_n(d, r.len() / d as usize));
        next = r.end;
    });
    assert_eq!(sizes, lengths);
    assert_eq!(next, subjects.len());
}

#[test]
fn bit_boundaries() {
    for p in 0..=64 {
        for d in [1, 2, 3, 63, 64, 65, 126, 127, 128, 129, 256, 4097] {
            let mut a = vec![1; p];
            a.extend([d, 2, d, 1, 1, 3, 1, d]);
            runs(&a);
        }
    }
    for n in 1..150 {
        runs(&vec![1; n]);
        runs(&[n as u32]);
    }
}

fn compare(edges: &[(u32, u32)]) {
    let n = edges.len();
    let mut rows = BTreeMap::new();
    let mut columns = BTreeMap::new();
    for &(x, y) in edges {
        *rows.entry(x).or_insert(0u32) += 1;
        *columns.entry(y).or_insert(0u32) += 1;
    }
    let mut h = BTreeMap::new();
    for &(x, y) in edges {
        *h.entry((rows[&x], columns[&y])).or_insert(0u64) += 1;
    }
    let positions = columns
        .keys()
        .enumerate()
        .map(|(idx, &id)| (id, idx as u32))
        .collect::<BTreeMap<_, _>>();
    let mut order = edges.to_vec();
    order.sort_unstable();
    assert!(order.windows(2).all(|w| w[0] < w[1]));
    let s = Spec {
        n,
        g: columns.len(),
        p: 1,
        axes: 0,
        hot: 0,
        mode: b'F',
        b: 9,
        r: 64,
        q: 1,
        hist_max: 0,
        walk: 0,
        sample: 0,
        main: 0,
        tail: 0,
    };
    let mut cells = vec![];
    let mut stats = vec![];
    let mut writer = Census::new(&mut cells, &mut stats, 1).unwrap();
    writer
        .record(
            s,
            Rows::capture(&order.iter().map(|p| p.0).collect::<Vec<_>>()).unwrap(),
            &order.iter().map(|p| positions[&p.1]).collect::<Vec<_>>(),
            &columns.values().copied().collect::<Vec<_>>(),
        )
        .unwrap();
    let mut expected = b"TLJDM001".to_vec();
    expected.extend(1u32.to_le_bytes());
    expected.extend(0u32.to_le_bytes());
    expected.extend((h.len() as u32).to_le_bytes());
    expected.extend((n as u64).to_le_bytes());
    for (&(a, b), &z) in &h {
        expected.extend(a.to_le_bytes());
        expected.extend(b.to_le_bytes());
        expected.extend(z.to_le_bytes());
    }
    assert_eq!(cells, expected);
    let metrics = std::str::from_utf8(&stats)
        .unwrap()
        .lines()
        .nth(1)
        .unwrap()
        .split('\t')
        .map(|x| x.parse::<usize>().unwrap())
        .collect::<Vec<_>>();
    let mut counts = BTreeMap::new();
    for &d in rows.values() {
        *counts.entry(d as usize).or_insert(0usize) += d as usize;
    }
    let (d, m) = counts
        .into_iter()
        .max_by_key(|&(d, m)| (m, std::cmp::Reverse(d)))
        .unwrap();
    let saved = if columns.values().min() == columns.values().max() {
        n
    } else {
        m
    };
    assert_eq!(metrics.len(), 12);
    assert_eq!(metrics[5..9], [h.len(), d, saved, n - saved]);
}

#[test]
fn all_nonempty_three_by_four() {
    for mask in 1..4096 {
        compare(
            &(0..12)
                .filter(|i| mask & (1 << i) != 0)
                .map(|i| (i / 4, i % 4))
                .collect::<Vec<_>>(),
        );
    }
}

#[test]
fn long_classes_and_axis_swaps() {
    let mut edges = (0..4097).map(|v| (0, v)).collect::<Vec<_>>();
    edges.extend((1..=4101).map(|s| (s, 1)));
    edges.extend((1..=2048).map(|s| (s, 2)));
    edges.extend((0..4096).map(|v| (4102, v)));
    compare(&edges);
    compare(&edges.iter().map(|&(x, y)| (y, x)).collect::<Vec<_>>());
}
