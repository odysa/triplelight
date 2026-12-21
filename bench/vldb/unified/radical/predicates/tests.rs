use super::*;
use PredicateMode::*;

fn verify(v: &[u64]) {
    let mut distinct = v.to_vec();
    distinct.dedup();
    let k = distinct.len();
    let spread = v.last().zip(v.first()).map_or(0, |(a, b)| a - b);
    let mut w = Work::default();
    for mode in [Flat, Cuts, Sampled, Guarded] {
        let column = Predicates::build(v, mode);
        let (layout, n) = mode.quote(v.len(), k, spread).unwrap();
        assert_eq!(column.mode(), layout);
        let mut body = Body::default();
        column.register(&mut body);
        let mut bytes = Vec::new();
        body.write(&mut bytes).unwrap();
        assert_eq!(bytes.len() as u64, n);
        let mut stream = bytes.as_slice();
        let mut input = Image::new(&mut stream, n);
        let parsed = Predicates::read(&mut input, layout.marker(), v.len() as u64).unwrap();
        input.finish().unwrap();
        assert_eq!(parsed.len(), v.len());
        for (i, &p) in v.iter().enumerate() {
            assert_eq!(parsed.get(i, &mut w), p);
        }
        for p in distinct
            .iter()
            .flat_map(|&p| [p, p.saturating_sub(1), p.saturating_add(1)])
            .chain([0, 1, u64::MAX])
        {
            assert_eq!(
                parsed.range(p, &mut w),
                v.partition_point(|&x| x < p)..v.partition_point(|&x| x <= p)
            );
        }
    }
}

#[test]
fn extended_and_mixed_blocks() {
    verify(&[]);
    for n in [1, 2, 63, 64, 65, 511, 512, 513, 1023, 1024, 1025, 4097] {
        // Every label distinct, one huge run, monotone small repeats.
        verify(&(0..n as u64).collect::<Vec<_>>());
        verify(&vec![u64::MAX; n]);
        verify(&(0..n as u64).map(|i| 3 * (i / 2)).collect::<Vec<_>>());
    }
    for p in [1, 511, 512, 513, 2047, 2048, 2049] {
        let mut v = vec![0; p];
        v.extend(1..129);
        v.extend([u64::MAX; 8193]);
        verify(&v);
    }
    // Every page contains two predicates, at a different cut in each.
    let mut v = vec![];
    for j in 0..32 {
        for i in 0..BLOCK {
            v.push(2 * j + u64::from(i > j as usize));
        }
    }
    verify(&v);
}

#[test]
fn guarded_size_and_bad_counts() {
    assert_eq!(Guarded.quote(8192, 1, 0).unwrap(), (Flat, HEADER));
    assert_eq!(Guarded.quote(8192, 8192, 8191).unwrap(), (Cuts, 2 * HEADER));
    assert_eq!(Guarded.quote(8192, 2, u64::MAX).unwrap().0, Sampled);
    for (n, k, y) in [(0, 1, 0), (1, 0, 0), (1, 2, 1), (2, 1, 1), (3, 3, 1)] {
        assert!(Guarded.quote(n, k, y).is_err());
    }
    for runs in [
        [(1, 1), (2, 2)],
        [(1, 0), (1, 1)],
        [(1, 0), (2, 3)],
        [(1, 0), (2, 0)],
    ] {
        assert!(Predicates::catalog(runs.into_iter(), 3, Cuts).is_err());
    }
}

#[test]
fn reject_bad_keys_seams_and_samples() {
    fn image(cols: &[Column], mode: PredicateMode, limit: u64) -> bool {
        let mut bytes = Vec::new();
        for c in cols {
            c.write(&mut bytes).unwrap();
        }
        let mut stream = bytes.as_slice();
        let mut input = Image::new(&mut stream, bytes.len() as u64);
        Predicates::read(&mut input, mode.marker(), limit).is_ok() && input.finish().is_ok()
    }
    let candidate = |p: &[u64], t: &[u64]| image(&[Column::new(p), Column::new(t)], Cuts, 4096);
    assert!(candidate(&[0, 0, 5], &[0, 0, 2, 9]));
    assert!(!candidate(&[0, 7, 5], &[0, 0, 2, 9]));
    assert!(!candidate(&[u64::MAX; 2], &[0, 0, 2]));
    assert!(!candidate(&[0, 0, 5], &[0, 8, 3, 9]));
    assert!(!candidate(&[0, 0, 5], &[1, 3, 7, 9]));
    assert!(!candidate(&[0, 0], &[0, 0, 4095]));
    assert!(!candidate(&[0, 0, 5], &[0, 1, 2]));
    assert!(!candidate(&[], &[1]));
    let v: Vec<_> = (0..2049).map(|x| x / 257).collect();
    let catalog = Predicates::build(&v, Sampled);
    let mut body = Body::default();
    catalog.register(&mut body);
    let mut bytes = Vec::new();
    body.write(&mut bytes).unwrap();
    for bit in 0..64 {
        let mut b = bytes.clone();
        let t = b.len() - 8 + bit / 8;
        b[t] ^= 1 << (bit % 8);
        let mut stream = b.as_slice();
        let mut input = Image::new(&mut stream, b.len() as u64);
        assert!(Predicates::read(&mut input, b'C', v.len() as u64).is_err());
    }
}
