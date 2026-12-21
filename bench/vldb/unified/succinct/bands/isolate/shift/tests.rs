use super::*;

fn chart(n: usize, degrees: impl IntoIterator<Item = usize>) -> Chart {
    let mut count = 0;
    let mut edits = Vec::new();
    for (row, degree) in degrees.into_iter().enumerate() {
        count += degree;
        if degree != 1 {
            edits.push(row as u64 | ((count as u64) << 32));
        }
    }
    Chart { count, d: n, edits }
}

#[test]
fn displacement_oracle_includes_zero_degree_runs_and_multi_hit_rows() {
    let mut w = Work::default();
    for n in 1..=8 {
        for mask in 0..1usize << (2 * n) {
            let degrees: Vec<_> = (0..n).map(|i| (mask >> (2 * i)) & 3).collect();
            let map = chart(n, degrees.iter().copied());
            let mut position = 0;
            let mut c = map.cursor(0, &mut w);
            for (i, &degree) in degrees.iter().enumerate() {
                let want = position..position + degree;
                assert_eq!(map.position(i, &mut w).1, position);
                assert_eq!(map.slots(i, &mut w), want);
                assert_eq!(c.take(i, &mut w), want);
                for j in want {
                    assert_eq!(map.owner(j, &mut w), i);
                }
                position += degree;
            }
            assert_eq!(map.count, position);
            assert_eq!(map.position(n, &mut w).1, position);
        }
    }
    assert_eq!((w.decoded, w.buffered, w.sorted), (0, 0, 0));
}

fn make(d: usize, t: usize) -> (Shifted, Vec<Vec<usize>>) {
    let mut columns = vec![vec![]; 7];
    let mut rows = Vec::new();
    let mut n = 0u32;
    for i in 0..d {
        let mut digits = vec![(5 * i + t) % 7];
        if (i + t).is_multiple_of(131) || i % 397 == 25 || i == 1 {
            digits.clear();
        } else if (i + 3 * t).is_multiple_of(103) || [2, 63, 64, 65, d - 1].contains(&i) {
            digits = (0..7).step_by(2).collect();
        }
        for &x in &digits {
            columns[x].push(n);
            n += 1;
        }
        rows.push(digits);
    }
    let chart = chart(d, rows.iter().map(Vec::len));
    let data = Vertical::build(n as usize, 7, columns.iter());
    (Shifted { chart, data }, rows)
}

#[test]
fn shifted_pullbacks_intersect_excepted_and_ordinary_subranges() {
    for d in [63, 64, 65, 127, 128, 129, 4129] {
        let (left, x) = make(d, 0);
        let (right, y) = make(d, 1);
        let mut work = Work::default();
        for r in [0..d, 1..d - 1, 2..2, 38..d, 0..9, 16..48, d / 2..d] {
            for a in 0..7 {
                for b in 0..7 {
                    for (other, z) in [(&left, &x), (&right, &y)] {
                        if ptr::eq(&left, other) && a == b {
                            continue;
                        }
                        let want: Vec<_> = r
                            .clone()
                            .filter(|&i| x[i].contains(&a) && z[i].contains(&b))
                            .collect();
                        assert_eq!(
                            Shifted::join((&left, a), (other, b), r.clone(), &mut work, None),
                            want.len() as u64
                        );
                        for cap in [1, usize::MAX] {
                            let mut got = vec![];
                            let n = Shifted::join(
                                (&left, a),
                                (other, b),
                                r.clone(),
                                &mut work,
                                Some(&mut |o, _| {
                                    got.push(o);
                                    got.len() < cap
                                }),
                            );
                            assert_eq!(got.len() as u64, n);
                            assert_eq!(got, want[..want.len().min(cap)]);
                        }
                    }
                }
            }
        }
        assert_eq!((work.decoded, work.buffered, work.sorted), (0, 0, 0));
    }
}

#[test]
fn shifted_plan_declines_excessive_defects_or_count_overflow() {
    for d in [513, 4096] {
        let mut columns = vec![vec![]; 32];
        for i in 0..d {
            for j in 0..4 {
                columns[(4 * i + j * 4 + i % 4) % 32].push(i as u32);
            }
        }
        assert!(Plan::price(d, &columns).is_none());
    }
    let huge = vec![vec![1; u16::MAX as usize + 1], vec![1, 2]];
    assert!(Plan::price(huge[0].len(), &huge).is_none());
}
