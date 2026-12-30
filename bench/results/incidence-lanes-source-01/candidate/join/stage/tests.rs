use super::Stage;
use crate::{Cost, Policy, Result, join, wire::Catalog};

#[test]
fn geometry_includes_strict_ties_and_fallback() {
    let n = 1usize << 26;
    for (rows, g, b, baseline, width) in [
        (n, n / 4, 18, Policy::Guard, 0),
        (n, n / 4 + 1, 18, Policy::Joint, 0),
        (n, n - 1, 18, Policy::Joint, 0),
        (n, n / 4 - 1, 18, Policy::Guard, 256),
        (n - 1, n / 4 - 1, 18, Policy::Guard, 0),
        (n, n / 4 - 1, 19, Policy::Guard, 0),
    ] {
        let simple = Policy::Simple.plan(rows, g, b);
        assert_eq!((simple.0 as u8, simple.1), (baseline as u8, 0));
        let planned = Policy::Hybrid256.plan(rows, g, b);
        let choice = if width == 0 { baseline } else { Policy::Joint };
        assert_eq!((planned.0 as u8, planned.1), (choice as u8, width));
        assert_eq!(Policy::Hybrid2048.plan(rows, g, b).1, width * 8);
        assert_eq!(Policy::Stage256.plan(rows, g, b).1, 256);
        assert_eq!(Policy::Stage2048.plan(rows, g, b).1, 2048);
    }
    assert!(Stage::<2048>::open::<true>(2049, &mut Cost::default()).is_err());
}

fn put(data: &mut Vec<u64>, pos: &mut usize, n: usize, value: usize) {
    for i in 0..n {
        if (*pos).is_multiple_of(64) {
            data.push(0);
        }
        data[*pos / 64] |= ((value as u64 >> i) & 1) << (*pos % 64);
        *pos += 1;
    }
}

// Two inverse lanes. Two mixed-degree non-unit objects cross a 2048
// stripe boundary. Seventeen singleton columns form a terminal jump in
// a partially filled lane. No external graph, timing, or native mapping.
fn example(corrupt: bool) -> (Vec<u64>, u128) {
    let n = 4096 + 37 + 17;
    let mut triples = Vec::new();
    let mut subject = 0usize;
    for size in [4096, 37] {
        for i in 0..size {
            if i % 5 != 1 {
                subject += 1;
            }
            let object = [0usize, 1, 0, 0, 1][i % 5];
            triples.push((subject, object));
        }
    }
    for k in 2..19 {
        subject += 1;
        triples.push((subject, k));
    }
    let mut degrees = vec![0u64; n + 1];
    let mut posts = vec![[Vec::new(), Vec::new()]; 19];
    for (i, &(s, o)) in triples.iter().enumerate() {
        degrees[s] += 1;
        posts[o][i >> 12].push(i % 4096);
    }
    let expected = triples
        .iter()
        .map(|&(s, o)| degrees[s] as u128 * (posts[o][0].len() + posts[o][1].len()) as u128)
        .sum();

    let mut histogram = Vec::new();
    let mut bits = 0;
    let mut ends = Vec::new();
    let mut end = 0;
    for [a, b] in &posts {
        let d = a.len() + b.len();
        end += d as u64;
        ends.push(end);
        // For q=2, a singleton stores its lane. A non-singleton
        // stores the cumulative count in lane zero.
        let x = if d == 1 { 1 } else { a.len() };
        let width = d.ilog2() as usize;
        put(&mut histogram, &mut bits, width, x);
        put(&mut histogram, &mut bits, 2, 1 << (x >> width));
    }
    let mut inverse = Vec::new();
    let mut pos = 0;
    for j in 0..2 {
        for (k, post) in posts.iter().enumerate() {
            for &local in &post[j] {
                let bad = corrupt && j == 1 && k == 1;
                put(&mut inverse, &mut pos, 12, if bad { 4095 } else { local });
            }
        }
    }
    let n = n as u64;
    let mut data = vec![
        u64::from_le_bytes(*b"TLRECT02"),
        1,
        n,
        7,
        n,
        19,
        u64::from_le_bytes(*b"COARSE01"),
        u64::from_le_bytes(*b"TLBLK001"),
        73,
        12,
        64,
        0,
        0,
        0,
        bits as u64,
        n,
        0,
        64,
    ];
    data.extend(triples.iter().map(|&(s, _)| s as u64));
    data.extend([19, 0, 64]);
    data.extend(ends);
    data.extend([19, 1, 65]);
    data.extend([19, 0, 65, 19, 1, 65, 0, 0, 0]);
    data.extend(histogram);
    data.extend(inverse);
    let length = (data.len() * 8) as u64;
    data.extend([
        7,
        n,
        0,
        length,
        u64::from_le_bytes(*b"TLCRS001"),
        1,
        n,
        length,
    ]);
    (data, expected)
}

#[test]
fn packed_equivalence_and_partial_drains() -> Result<()> {
    let (data, expected) = example(false);
    let image = Catalog::read(&data)?;
    image.walk(|f| {
        let mut base = Cost::default();
        assert_eq!(
            join::execute::<true>(&f, Policy::Joint, &mut base)?,
            expected
        );
        base.check(&f, Policy::Joint)?;
        assert_eq!(base.skipped_ones, 17);
        assert!(base.straddles > 0);
        for arm in [Policy::Stage256, Policy::Stage2048] {
            let mut cost = Cost::default();
            assert_eq!(join::execute::<true>(&f, arm, &mut cost)?, expected);
            cost.check(&f, arm)?;
            assert_eq!(cost.stage_batches, 4096 / cost.stage_width + 1);
            assert_eq!(cost.stage_reads, 4150);
            let mut old_layout = cost.columns();
            old_layout[25] -= cost.stage_bytes as u128;
            assert_eq!(&old_layout[..32], &base.columns()[..32]);
            let mut quiet = Cost::default();
            assert_eq!(join::execute::<false>(&f, arm, &mut quiet)?, expected);
            assert_eq!(quiet.columns(), [0; 39]);
        }
        Ok(())
    })
}

#[test]
fn bad_residual_in_partial_lane_fails_closed() -> Result<()> {
    let (data, _) = example(true);
    Catalog::read(&data)?.walk(|f| {
        for arm in [Policy::Joint, Policy::Stage256, Policy::Stage2048] {
            let outcome = join::execute::<true>(&f, arm, &mut Cost::default());
            assert_eq!(outcome.unwrap_err().to_string(), "bad inverse slot");
        }
        Ok(())
    })
}
