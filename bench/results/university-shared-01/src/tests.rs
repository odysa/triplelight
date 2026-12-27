use crate::planner::{Method, Part, Planner};
use crate::store::{CountStats, ORDERS};
use crate::*;
use std::ops::Range;

fn shuffle(v: &mut [u32], mut seed: u64) {
    for i in (1..v.len()).rev() {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(779);
        v.swap(i, (seed >> 24) as usize % (i + 1));
    }
}

#[test]
fn stable_branch_inverses_and_all_fences() {
    for width in [1, 2, 7, 19] {
        for arity in [2, 3, 4, 5, 9, 12, 16, 31, 32, 33] {
            let parent = width * arity;
            let n = 3 * parent;
            let mut labels: Vec<_> = (0..n).map(|j| (j / width) as u32).collect();
            for (i, q) in labels.chunks_exact_mut(parent).enumerate() {
                shuffle(q, (7 + i) as u64)
            }
            let mut out = Out(Vec::new());
            Stage::emit(&mut out, parent, width, labels.clone()).unwrap();
            let stage = Stage::read(&mut Input(&out.0), n, parent).unwrap();
            let mut orders: Vec<_> = (0..n).collect();
            orders.sort_unstable_by_key(|&i| (labels[i], i));
            for (j, &s) in orders.iter().enumerate() {
                assert_eq!(stage.forward(s), j);
                assert_eq!(stage.reverse(j), s)
            }
            for lo in (0..n).step_by(width) {
                for t in 0..=n {
                    assert_eq!(
                        stage.prefix(lo, t),
                        lo + orders[lo..lo + width].partition_point(|&s| s < t)
                    )
                }
            }
        }
    }
}

// Small uncompressed single-segment zstd frames exercise the actual
// incumbent decoder without any external fixture or compressor.
fn pages(values: &[u64]) -> Vec<u8> {
    let mut out = Out(b"Q124".to_vec());
    out.number(values.len());
    out.number(256);
    out.number(0);
    out.0.resize(16 + values.len().div_ceil(256) * 16, 0);
    for (i, chunk) in values.chunks(256).enumerate() {
        let m = chunk.len() * 8;
        let mut f = vec![0x28, 0xb5, 0x2f, 0xfd];
        if m < 256 {
            f.extend_from_slice(&[0x20, m as u8])
        } else {
            f.push(0x60);
            f.extend_from_slice(&((m - 256) as u16).to_le_bytes())
        }
        f.extend_from_slice(&((m as u32 * 8 + 1).to_le_bytes()[..3]));
        for lane in 0..8 {
            let mut prev = chunk[0];
            for &x in chunk {
                f.push((x - prev).to_le_bytes()[lane]);
                prev = x
            }
        }
        let mut dir = Out(Vec::new());
        dir.long(chunk[0]);
        dir.number(out.0.len());
        dir.number(f.len());
        out.0[16 + i * 16..32 + i * 16].copy_from_slice(&dir.0);
        out.0.extend_from_slice(&f)
    }
    out.0
}
fn feed(n: usize, moved: usize) -> Vec<u8> {
    assert!(n % 420 == 0);
    let mut out = Out(b"FEED133A".to_vec());
    out.number(8);
    out.number(WORD);
    for j in 0..8 {
        let mut a = vec![];
        for i in 0..n {
            let g = (137 * i + 71) % n;
            let obj = match j {
                0 => 10000 + 3 * (g / 4),
                1 => 20001 + 2 * g,
                2 => 30000 + g / 140,
                3 => 20000 + 2 * if g < moved { (g + 1) % moved } else { g },
                4 => 40000 + g / 28,
                5 => 60000 + 2 * (g / 4),
                6 => 80000 + i,
                _ => 90000 + i / 180,
            };
            let x = ((1 + 2 * i) as u64) << WORD;
            a.push(x + obj as u64);
            if j == 5 || j == 6 && i % 2 == 0 {
                a.push(x + obj as u64 + 1)
            }
        }
        let mut b: Vec<_> = a
            .iter()
            .map(|&v| ((v & KEY) << WORD) | (v >> WORD))
            .collect();
        b.sort_unstable();
        let (pso, pos) = (pages(&a), pages(&b));
        out.number(11 + j);
        out.number(a.len());
        out.number(pso.len());
        out.number(pos.len());
        out.0.extend_from_slice(&pso);
        out.0.extend_from_slice(&pos)
    }
    out.0
}
fn detect(a: &Source) -> Profile {
    Profile::detect(a.p, &a.pso, &a.pos).unwrap()
}
fn paired(src: &[Source]) -> Vec<Profile> {
    [1, 3, 2, 4, 0, 5]
        .into_iter()
        .map(|j| detect(&src[j]))
        .collect()
}
fn fuse(src: &[Source]) -> Vec<u8> {
    let p = paired(src);
    let unit = Family::emit(&[&p[0], &p[1]], &[], false)
        .or_else(|_| Family::repaired(&p[0], &p[1], false))
        .unwrap();
    let grouped = Family::emit(&[], &[&p[2], &p[3], &p[4], &p[5]], false).unwrap();
    let blob = Family::combine(&unit, &grouped).unwrap();
    let owner = Family::read(&blob).unwrap();
    assert_eq!(owner.shape().len(), 3);
    let whole = Part {
        mask: 63,
        kind: 1,
        split: 0,
        body: blob,
    };
    let a = &src[6];
    let raw = Part {
        mask: 64,
        kind: 0,
        split: a.raw[0].len(),
        body: [a.raw[0].as_slice(), a.raw[1].as_slice()].concat(),
    };
    let seg = Part {
        mask: 128,
        kind: 2,
        split: 0,
        body: Segments::emit(src[7].p, &src[7].pso).unwrap(),
    };
    let live = owner.retained()
        + Segments::read(&seg.body).unwrap().retained()
        + size_of::<Twin>()
        + raw.body.len()
        + 3 * store::body_slot();
    let disk = whole.body.len() + raw.body.len() + seg.body.len();
    Store::emit(src, &[whole, raw, seg], disk, live).unwrap()
}
fn differential(v: &Store, src: &[Source]) {
    for o in ORDERS {
        let mut expected = vec![];
        for s in src {
            for &k in &s.pso {
                let term = [k >> WORD, s.p, k & KEY];
                expected.push(o.map(|t| term[t]))
            }
        }
        expected.sort_unstable();
        let mut actual = vec![];
        v.scan(o, [0; 3], usize::MAX, |_, k| actual.push(k));
        assert_eq!(expected, actual);
        for &k in expected.iter().step_by(137) {
            for a in [
                k,
                [k[0], k[1], k[2] + 1],
                [k[0], u64::MAX, k[2]],
                [0; 3],
                [u64::MAX; 3],
            ] {
                let idx = expected.partition_point(|&v| v < a);
                assert_eq!(v.seek(o, a), expected.get(idx).copied());
                for m in 0..=3 {
                    let l = expected.partition_point(|q| q[..m] < a[..m]);
                    let h = expected.partition_point(|q| q[..m] <= a[..m]);
                    assert_eq!(v.prefix(o, &a[..m]), h - l)
                }
            }
        }
    }
    for (i, s) in src.iter().enumerate() {
        for (r, col) in [(false, &s.pso), (true, &s.pos)] {
            for (j, &k) in col.iter().enumerate() {
                let q = [k >> WORD, k & KEY];
                assert_eq!(v.at(i, r, j), q);
                assert_eq!(v.lower(i, r, q), j)
            }
        }
    }
}
#[test]
fn full_directory_orders_skips_and_covers() {
    let raw = feed(420, 0);
    let src = Source::load(&raw).unwrap();
    let image = fuse(&src);
    let v = Store::read(&image).unwrap();
    assert_eq!(v.counts(), [630, 2940, 420]);
    differential(&v, &src);
    let trial = Planner::new(&src, false).unwrap();
    for m in Method::ALL {
        assert!(!m.name().is_empty());
        let body = trial.select(m).unwrap();
        let current = Store::read(&body).unwrap();
        assert!(current.retained() > 0);
        differential(&current, &src)
    }
}
fn brute(src: &[Source], f: &[(usize, u64)], r: Range<u64>) -> usize {
    if r.is_empty() {
        return 0;
    }
    src[0]
        .pso
        .iter()
        .filter(|&&v| {
            let x = v >> WORD;
            r.contains(&x)
                && f.iter()
                    .all(|&(j, y)| src[j].pso.binary_search(&((x << WORD) + y)).is_ok())
        })
        .count()
}
#[test]
fn shared_levels_mixed_and_repeated_terms() {
    let src = Source::load(&feed(840, 0)).unwrap();
    let bytes = fuse(&src);
    let v = Store::read(&bytes).unwrap();
    let mut stats = CountStats::default();
    for i in (0..840).step_by(7) {
        let key = |j: usize, k: usize| src[j].pso[k] & KEY;
        let mut f = vec![
            (0, key(0, i)),
            (4, key(4, i)),
            (2, key(2, i)),
            (5, key(5, 2 * i)),
            (5, key(5, 2 * i + 1)),
            (0, key(0, i)),
            (1, key(1, i)),
            (3, key(3, i)),
            (7, key(7, i)),
        ];
        for t in 0..=1 {
            if t == 1 {
                f[1].1 = key(4, (i + 383) % 840)
            }
            for len in 1..=f.len() {
                for b in [0..u64::MAX, 0..i as u64 * 2, 17..1024, 20..20] {
                    assert_eq!(
                        v.common(&f[..len], b.clone(), &mut stats),
                        brute(&src, &f[..len], b)
                    )
                }
            }
        }
    }
    assert!(
        stats.grouped > 0
            && stats.fallback > 0
            && stats.conflicts > 0
            && stats.ordinals > 0
            && stats.ranks > 0
    )
}
#[test]
fn changed_ranks_exact_patches_and_clean_declines() {
    for m in [2, 3, 16, 64, 65, 180] {
        let src = Source::load(&feed(420, m)).unwrap();
        let u = paired(&src);
        let (a, b) = (&u[0], &u[1]);
        assert!(Family::emit(&[a, b], &[], false).is_err());
        let candidate = Family::repaired(a, b, false);
        if m > 64 {
            assert_eq!(candidate.unwrap_err(), "patch pressure");
            let plan = Planner::new(&src, false).unwrap();
            differential(
                &Store::read(&plan.select(Method::Fused).unwrap()).unwrap(),
                &src,
            );
            continue;
        }
        assert_eq!(Family::read(&candidate.unwrap()).unwrap().edits(), m);
        let v = Store::read(&fuse(&src)).unwrap();
        differential(&v, &src);
        for i in 0..420 {
            let x = (i / 3) as u64..(i + 500) as u64;
            let y = 20000..20000 + 2 * i as u64 / 3;
            let z = 20000 + (2 * i % 133) as u64..20000 + 2 * i as u64;
            let mut visits = Visits::default();
            let count = (0..420)
                .filter(|&k| {
                    x.contains(&(src[1].pso[k] >> WORD))
                        && y.contains(&(src[1].pso[k] & KEY))
                        && z.contains(&(src[3].pso[k] & KEY))
                })
                .count();
            assert_eq!(v.paired_box(1, 3, x, y, z, &mut visits), Some(count));
            let f = [(1, src[1].pso[i] & KEY), (3, src[3].pso[i] & KEY)];
            assert_eq!(v.common(&f, 0..u64::MAX, &mut CountStats::default()), 1)
        }
    }
}
#[test]
fn same_marginals_are_insufficient() {
    let src = Source::load(&feed(420, 0)).unwrap();
    let mut u = paired(&src);
    let mut j = 0;
    while u[3].labels[j] == u[3].labels[0] {
        j += 1
    }
    u[3].labels.swap(0, j);
    assert_eq!(
        Family::emit(&[], &[&u[3], &u[4]], false).unwrap_err(),
        "crossing class"
    );
    u[3].x[1] += 1;
    assert_eq!(
        Family::emit(&[], &[&u[3], &u[4]], false).unwrap_err(),
        "different subjects"
    );
    assert!(Profile::detect(src[6].p, &src[6].pso, &src[6].pos).is_err());
    let mut z = src[5].pso.clone();
    let mut first = 1;
    while z[first * 2] == z[0] {
        first += 1
    }
    let j = 2 * first + 1;
    let a = z[1] & KEY;
    let b = z[j] & KEY;
    z[1] = (z[1] & !KEY) + b;
    z[j] = (z[j] & !KEY) + a;
    assert!(Profile::detect(src[5].p, &z, &src[5].pos).is_err());
}
fn fix(v: &mut [u8]) {
    let n = v.len() - 4;
    let sum = crc(&v[..n]);
    v[n..].copy_from_slice(&sum.to_le_bytes())
}
#[test]
fn truncated_streams_directory_and_repaired_crc() {
    let src = Source::load(&feed(420, 3)).unwrap();
    let bytes = fuse(&src);
    for end in (0..bytes.len()).step_by(101) {
        assert!(Store::read(&bytes[..end]).is_err())
    }
    for k in [0, 8, 12, 16, 24, 28, 32, 36, 40, 44, 48, 56, 64, 72, 76] {
        let mut bad = bytes.clone();
        bad[k] ^= 0x80;
        fix(&mut bad);
        assert!(Store::read(&bad).is_err())
    }
    let at = 32 + 8 * 48;
    let len = u64::from_le_bytes(bytes[56..64].try_into().unwrap()) as usize;
    for i in [0, 8, 12, 16, 20, 28, 32, 36] {
        let mut a = bytes.clone();
        if i == 32 || i == 36 {
            a[at + i..at + i + 4].fill(0xff)
        } else {
            a[at + i] ^= 0x80
        }
        fix(&mut a[at..at + len]);
        fix(&mut a);
        assert!(Store::read(&a).is_err(), "payload offset {i}")
    }
    let first = at + len;
    for k in [0, 4, 8, 12, 16, 24, 28, 61, 132] {
        let mut a = bytes.clone();
        a[first + k] ^= 128;
        fix(&mut a);
        if let Ok(r) = Store::read(&a) {
            differential(&r, &src)
        }
    }
    let mut wrong = src[0].raw[1].clone();
    wrong[0] = 0;
    assert!(Twin::new(&src[0].raw[0], &wrong, 420).is_err());
    assert!(Twin::new(&src[0].raw[0], &src[1].raw[1], 420).is_err());
}

#[test]
fn bounded_search_can_lose_on_crossing_supports() {
    let mut input = Source::load(&feed(420, 0)).unwrap();
    let q = &mut input[4];
    let r = (1..q.pso.len())
        .find(|&k| q.pso[0] & KEY != q.pso[k] & KEY)
        .unwrap();
    let (a, b) = (q.pso[0] & KEY, q.pso[r] & KEY);
    q.pso[0] = (q.pso[0] & !KEY) | b;
    q.pso[r] = (q.pso[r] & !KEY) | a;
    q.pos = q
        .pso
        .iter()
        .map(|&v| ((v & KEY) << WORD) + (v >> WORD))
        .collect();
    q.pos.sort_unstable();
    q.raw = [pages(&q.pso), pages(&q.pos)];
    let short = Planner::quick(&input, false)
        .unwrap()
        .select(Method::Fused)
        .unwrap();
    let full = Planner::new(&input, false)
        .unwrap()
        .select(Method::Fused)
        .unwrap();
    assert!(short.len() > full.len(), "deliberate short-plan loss");
    differential(&Store::read(&short).unwrap(), &input);
    differential(&Store::read(&full).unwrap(), &input)
}
