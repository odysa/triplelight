//! Same endpoint output for repeated forward scans and a deferred join.
use super::{finish, Archive, Digest, Meter, Query, Traffic, Triple};
use crate::paged::{endpoint_counts, Join, Witnesses};
use std::{
    fs::{self, File},
    io,
    time::Instant,
};

fn repeat(
    archive: &mut Archive<&mut Meter>,
    s: u64,
    [p, q, r]: Triple,
    batch: usize,
    t: &mut Traffic,
    emit: &mut dyn FnMut(u64, u64) -> bool,
) -> io::Result<Join> {
    let mut stars = [Vec::new(), Vec::new()];
    for (i, b) in [p, r].into_iter().enumerate() {
        if i == 1 && p == r {
            continue;
        }
        archive.buffered(
            Query::new([0, 1, 2], &[s, b], 0, None)?,
            batch,
            t,
            &mut |row| {
                stars[i].push(row[2]);
                true
            },
        )?;
        t.local.buffered += stars[i].len() as u64;
    }
    let xs = &stars[0];
    let ys = &stars[usize::from(p != r)];
    let mut stats = Join {
        anchor_leaves: t.leaves,
        ..Default::default()
    };
    if xs.is_empty() || ys.is_empty() {
        return Ok(stats);
    }
    let mut counts = vec![0u64; ys.len()];
    t.local.buffered += counts.len() as u64;
    for &x in xs {
        archive.buffered(
            Query::new([0, 1, 2], &[x, q], 0, None)?,
            batch,
            t,
            &mut |row| {
                stats.axis_checks += 1;
                if let Ok(i) = ys.binary_search(&row[2]) {
                    counts[i] += 1;
                }
                true
            },
        )?;
    }
    for (&y, n) in ys.iter().zip(counts) {
        if n != 0 && !emit(y, n) {
            break;
        }
    }
    Ok(stats)
}

pub(crate) fn probe(image: &str, method: &str, batch: usize, trace: &str) -> io::Result<()> {
    let bytes = fs::read(trace)?;
    let (queries, tail) = bytes.as_chunks::<32>();
    assert!(tail.is_empty() && !queries.is_empty());
    for (sample, raw) in queries.iter().enumerate() {
        let [s, p, q, r] =
            std::array::from_fn(|i| u64::from_le_bytes(raw[8 * i..8 * i + 8].try_into().unwrap()));
        let mut d = Digest::default();
        let mut witnesses = 0u128;
        let mut last = None;
        let mut emit = |y, n| {
            assert!(n > 0 && last.is_none_or(|v| v < y));
            last = Some(y);
            witnesses += u128::from(n);
            d.word(y);
            d.id(n)
        };
        let mut meter = Meter {
            file: File::open(image)?,
            bytes: 0,
            reads: 0,
            seeks: 0,
        };
        let mut t = Traffic::default();
        let clock = Instant::now();
        let mut archive = Archive::open(&mut meter, &mut t)?;
        let result = match method {
            "join_forest" => endpoint_counts(
                &mut archive,
                s,
                [p, q, r],
                Witnesses::All,
                &mut t,
                &mut emit,
            )?,
            "join_peel" => endpoint_counts(
                &mut archive,
                s,
                [p, q, r],
                Witnesses::SeparateAnchor,
                &mut t,
                &mut emit,
            )?,
            "join_repeat" => repeat(&mut archive, s, [p, q, r], batch, &mut t, &mut emit)?,
            _ => unreachable!(),
        };
        let ns = clock.elapsed().as_nanos();
        let rows = d.count;
        let hash = finish(d);
        let Meter {
            bytes,
            reads,
            seeks,
            ..
        } = meter;
        let Traffic {
            directory,
            images,
            leaves,
            local: w,
            schedule: a,
            ..
        } = t;
        assert_eq!(bytes, directory + images);
        assert_eq!(seeks, leaves + a.directory_calls);
        assert_eq!(a.reopened, 0);
        let Join {
            anchor_leaves,
            saved_leaves,
            saved_bytes,
            deferred,
            reused,
            projected,
            axis_checks,
            self_hits,
        } = result;
        println!(
            r#"{{"sample":{sample},"rows":{rows},"witnesses":{witnesses},"hash":{hash},"ns":{ns},"bytes":{bytes},"reads":{reads},"seeks":{seeks},"images":{images},"directory":{directory},"leaves":{leaves},"anchor_leaves":{anchor_leaves},"saved_leaves":{saved_leaves},"saved_bytes":{saved_bytes},"deferred":{deferred},"reused":{reused},"projected":{projected},"axis_checks":{axis_checks},"self_hits":{self_hits},"decoded":{},"sorted":{},"buffered":{},"local_read_bytes":{},"peak_queue_bytes":{}}}"#,
            w.decoded, w.sorted, w.buffered, w.read_bytes, a.peak_queue_bytes
        );
    }
    Ok(())
}
