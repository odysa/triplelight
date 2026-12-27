//! Untimed differential and accounting harness. References are the
//! original authenticated projections, separate from every reopened body.
use crate::{
    KEY, Source, Store, Visits, WORD,
    planner::{Method, Planner},
    store::{CountStats, ORDERS},
};
use std::{
    fs::{self, File},
    io::Write,
    ops::Range,
    path::Path,
};

fn ordered(s: &Source, o: [usize; 3]) -> &[u64] {
    if o.iter().position(|&q| q == 0) < o.iter().position(|&q| q == 2) {
        &s.pso
    } else {
        &s.pos
    }
}
fn key(p: u64, order: [usize; 3], v: u64) -> [u64; 3] {
    let mut out = [0; 3];
    let mut pair = [v & KEY, v >> WORD].into_iter().rev();
    for j in 0..3 {
        out[j] = if order[j] == 1 {
            p
        } else {
            pair.next().unwrap()
        }
    }
    out
}
fn oracle(src: &[Source], order: [usize; 3], q: [u64; 3]) -> [usize; 4] {
    let mut result = [0; 4];
    for s in src {
        let v = ordered(s, order);
        let at = |i| key(s.p, order, i);
        for k in 0..4 {
            let left = v.partition_point(|&u| at(u)[..k] < q[..k]);
            let right = v.partition_point(|&u| at(u)[..k] <= q[..k]);
            result[k] += right - left
        }
    }
    result
}
fn oracle_seek(src: &[Source], order: [usize; 3], q: [u64; 3]) -> Option<[u64; 3]> {
    src.iter()
        .filter_map(|s| {
            let a = ordered(s, order);
            let j = a.partition_point(|&v| key(s.p, order, v) < q);
            a.get(j).map(|&v| key(s.p, order, v))
        })
        .min()
}
fn prefix_checks(v: &Store, source: &[Source], order: [usize; 3]) -> [usize; 3] {
    let mut probes = 0;
    let mut found = 0;
    let mut skipped = 0;
    let mut compare = |q: [u64; 3]| {
        let w = oracle_seek(source, order, q);
        assert!(w == v.seek(order, q), "tuple lower bound mismatch");
        let truths = oracle(source, order, q);
        for k in 0..4 {
            assert!(v.prefix(order, &q[..k]) == truths[k], "prefix mismatch")
        }
        if probes % 41 == 0 {
            let mut pending = w;
            let mut rows = 0;
            v.scan(order, q, 11, |_, k| {
                assert!(Some(k) == pending, "range restart");
                rows += 1;
                let mut next = k;
                next[2] += 1;
                pending = oracle_seek(source, order, next)
            });
            assert!(pending.is_none() || rows == 11);
            skipped += rows
        }
        probes += 1;
        found += usize::from(truths[3] > 0)
    };
    compare([0; 3]);
    compare([KEY; 3]);
    compare([u64::MAX; 3]);
    for s in source {
        let a = ordered(s, order);
        for j in (0..a.len())
            .step_by((a.len() / 9).max(1))
            .chain([a.len() - 1])
        {
            let t = key(s.p, order, a[j]);
            compare(t);
            for k in 0..3 {
                let mut q = t;
                q[k] += 1;
                compare(q);
                q[k] = q[k].saturating_sub(2);
                compare(q);
            }
        }
    }
    [probes, found, skipped]
}
fn scan(v: &Store, source: &[Source], o: [usize; 3], full: bool) -> usize {
    let mut next = vec![0; source.len()];
    let mut past = None;
    let mut rows = 0;
    let limit = if full { usize::MAX } else { 1024 };
    v.scan(o, [0; 3], limit, |i, q| {
        let s = &source[i];
        let j = next[i];
        let a = ordered(s, o);
        assert!(j < a.len() && q == key(s.p, o, a[j]), "wrong row or order");
        assert!(past.is_none_or(|x| x < q), "nonmonotone global order");
        past = Some(q);
        next[i] += 1;
        rows += 1;
    });
    if full {
        assert!(source.iter().zip(next).all(|(s, k)| k == s.pso.len()))
    }
    rows
}
fn posting(v: &Source, o: u64) -> &[u64] {
    let a = &v.pos;
    &a[a.partition_point(|&q| q >> WORD < o)..a.partition_point(|&q| q >> WORD <= o)]
}
fn enumerate(source: &[Source], filters: &[(usize, u64)], bounds: &Range<u64>) -> usize {
    let lists: Vec<_> = filters
        .iter()
        .map(|&(i, o)| posting(&source[i], o))
        .collect();
    let smallest = *lists.iter().min_by_key(|s| s.len()).unwrap();
    smallest
        .iter()
        .filter(|&&pair| {
            let x = pair & KEY;
            bounds.contains(&x)
                && lists
                    .iter()
                    .all(|v| v.binary_search_by_key(&x, |q| q & KEY).is_ok())
        })
        .count()
}
fn exact(v: &Store, source: &[Source], steps: usize) -> [usize; 9] {
    let mut n = 0;
    let mut hits = 0;
    let mut total = 0;
    let mut stats = CountStats::default();
    for k in 0..steps {
        let mut filters = Vec::new();
        let row = (10139 * k + 17) % source[0].pso.len();
        let s = source[0].pso[row] >> WORD;
        for i in [0, 4, 2, 5] {
            let a = &source[i].pso;
            let j = a.partition_point(|&q| q >> WORD < s);
            assert_eq!(a[j] >> WORD, s);
            filters.push((i, a[j] & KEY));
            if i == 5 {
                assert_eq!(a[j + 1] >> WORD, s);
                filters.push((i, a[j + 1] & KEY))
            }
        }
        let mut options = vec![
            filters.clone(),
            filters[..2].to_vec(),
            filters[1..3].to_vec(),
            filters[3..].to_vec(),
        ];
        let mut bad = filters.clone();
        let alt = &source[0].pos;
        bad[0].1 = alt[(k * 30211) % alt.len()] >> WORD;
        options.push(bad);
        for j in [1, 3] {
            assert_eq!(source[j].pso[row] >> WORD, s);
            filters.push((j, source[j].pso[row] & KEY));
        }
        options.push(filters.clone());
        let mut changed = filters.clone();
        changed[5].1 = source[1].pso[(row + 1) % source[1].pso.len()] & KEY;
        options.push(changed);
        let mut mixed = filters[..1].to_vec();
        let y = &source[7].pso;
        let flag = y[y.partition_point(|&p| p >> WORD < s)] & KEY;
        mixed.push((7, flag));
        options.push(mixed);
        options.push(vec![
            (6, source[6].pso[k % source[6].pso.len()] & KEY),
            (0, filters[0].1),
        ]);
        options.push(vec![(0, filters[0].1), (5, u64::MAX)]);
        for f in options {
            for b in [0..u64::MAX, s..s + 1, s.saturating_sub(700)..s + 310] {
                let expected = enumerate(source, &f, &b);
                let got = v.common(&f, b, &mut stats);
                assert_eq!(got, expected, "fixed subject intersection");
                n += 1;
                hits += usize::from(got != 0);
                total += got
            }
        }
    }
    [
        n,
        hits,
        total,
        stats.grouped,
        stats.fallback,
        stats.ordinals,
        stats.ranks,
        stats.conflicts,
        stats.leaps,
    ]
}
fn paired(v: &Store, s: &[Source]) -> [usize; 5] {
    let u = &s[1];
    let w = &s[3];
    let n = u.pso.len();
    let mut all = Visits::default();
    let mut count = 0;
    let mut sum = 0;
    for step in 0..24 {
        let span = |k: usize, axis: &[u64]| {
            let a = axis[(k * 59717 + 23) % n] >> WORD;
            let b = axis[(k * 41771 + 708001) % n] >> WORD;
            if k % 4 == 0 {
                0..u64::MAX
            } else {
                a.min(b)..a.max(b) + 1
            }
        };
        let x = span(3 * step, &u.pso);
        let y = span(3 * step + 1, &u.pos);
        let z = span(3 * step + 2, &w.pos);
        let Some(got) = v.paired_box(1, 3, x.clone(), y.clone(), z.clone(), &mut all) else {
            return [0; 5];
        };
        let expected = u
            .pso
            .iter()
            .zip(&w.pso)
            .filter(|&(&a, &b)| {
                x.contains(&(a >> WORD)) && y.contains(&(a & KEY)) && z.contains(&(b & KEY))
            })
            .count();
        assert_eq!(got, expected);
        assert_eq!(
            Some(got),
            v.paired_box(3, 1, x, z, y, &mut Visits::default())
        );
        count += 1;
        sum += got
    }
    [count, sum, all.nodes, all.bulk, all.boundaries]
}
fn check_store(name: &str, v: &Store, source: &[Source], full: bool) {
    let mut hits = 0;
    for (i, s) in source.iter().enumerate() {
        for (rev, a) in [(false, &s.pso), (true, &s.pos)] {
            for j in (0..a.len()).step_by(4093).chain([a.len() - 1]) {
                let pair = [a[j] >> WORD, a[j] & KEY];
                assert_eq!(v.at(i, rev, j), pair);
                assert_eq!(v.lower(i, rev, pair), j);
                assert_eq!(v.lower(i, rev, [pair[0], pair[1] + 1]), j + 1);
                hits += 1;
            }
        }
    }
    println!("LOCAL {name} {hits}");
    for (j, o) in ORDERS.into_iter().enumerate() {
        let prefixes = prefix_checks(v, source, o);
        let rows = scan(v, source, o, full);
        println!(
            "ORDER {name} {j} {rows} {} {} {}",
            prefixes[0], prefixes[1], prefixes[2]
        )
    }
    println!(
        "COMMON {name} {:?}",
        exact(v, source, if full { 192 } else { 7 })
    );
    println!("BOX {name} {:?}", paired(v, source))
}
pub fn run() {
    let args: Vec<_> = std::env::args().collect();
    assert_eq!(args.len(), 3);
    let dir = Path::new(&args[2]);
    fs::create_dir(dir).unwrap();
    println!("ZSTD {}", codec133::version());
    let source = Source::load(&fs::read(&args[1]).unwrap()).unwrap();
    assert_eq!(source.len(), 8);
    let planner = Planner::new(&source, true).unwrap();
    for m in Method::ALL {
        let name = m.name();
        let content = planner.select(m).unwrap();
        let file = dir.join(format!("{name}.bin"));
        File::create_new(&file)
            .unwrap()
            .write_all(&content)
            .unwrap();
        let raw = fs::read(file).unwrap();
        assert!(raw == content);
        let v = Store::read(&raw).unwrap();
        println!(
            "STORE {name} {} {} {:?}",
            raw.len(),
            v.retained(),
            v.counts()
        );
        check_store(name, &v, &source, m == Method::Fused)
    }
    drop(planner);
    println!("MAXIMAL");
    let fast = Planner::quick(&source, true).unwrap();
    let out = fast.select(Method::Fused).unwrap();
    let path = dir.join("maximal.bin");
    File::create_new(&path).unwrap().write_all(&out).unwrap();
    let raw = fs::read(&path).unwrap();
    assert!(raw == out);
    let v = Store::read(&raw).unwrap();
    let equal = raw == fs::read(dir.join("fused.bin")).unwrap();
    println!(
        "DIRECT {} {} {}",
        raw.len(),
        v.retained(),
        usize::from(equal)
    );
    if !equal {
        check_store("maximal", &v, &source, true)
    }
    println!("OK")
}
