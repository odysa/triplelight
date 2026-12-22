use super::super::{Orientation, Relation, Shape};
use super::*;
use crate::contract::{Index, Triple, Work, ORDERS};
use std::cell::Cell;

fn tapes(mut rows: Vec<Triple>, order: Pos) -> (Vec<u8>, Vec<u8>) {
    let encode = |rows: &[Triple]| {
        rows.iter()
            .flatten()
            .flat_map(|word| word.to_le_bytes())
            .collect()
    };
    rows.sort_unstable();
    let spo = encode(&rows);
    rows.sort_unstable_by_key(|&row| Pos::Canonical.physical(row));
    if matches!(order, Pos::Physical) {
        rows.iter_mut()
            .for_each(|row| *row = Pos::Canonical.physical(*row));
    }
    (encode(&rows), spo)
}

struct Fragmented<'a> {
    bytes: &'a [u8],
    calls: usize,
    finished: &'a Cell<bool>,
}

impl Read for Fragmented<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        self.calls += 1;
        if self.calls.is_multiple_of(7) {
            return Err(io::ErrorKind::Interrupted.into());
        }
        let n = out.len().min(1 + self.calls % 43);
        self.bytes.read(&mut out[..n])
    }
}
impl Drop for Fragmented<'_> {
    fn drop(&mut self) {
        self.finished.set(true);
    }
}

fn compare(mut rows: Vec<Triple>) -> bool {
    rows.sort_unstable();
    let pivot = std::env::var("TL_SUCCINCT_PIVOT");
    let classic = Relation::place::<u32>(
        &rows,
        None,
        vec![],
        None,
        "off",
        None,
        (
            Shape {
                forest: None,
                axis: Orientation::Ternary(None),
            },
            pivot.as_deref().ok(),
        ),
    )
    .with_source_ranks();
    let mut expected = vec![];
    let expected_size = classic.encode(Some(&mut expected)).unwrap();
    let mut sorted = rows.clone();
    sorted.dedup();
    let n = sorted.len();
    let mut plan = Builder::new(n, usize::MAX).unwrap();
    // This control compares byte for byte with the classic ternary writer.
    plan.terminal = None;
    let grant = plan.array_bytes().into_iter().max().unwrap();
    let mut stamp = None;
    let mut bill = None;
    for format in [Pos::Physical, Pos::Canonical] {
        let (pos, spo) = tapes(rows.clone(), format);
        let ended = Cell::new(false);
        let mut result = vec![];
        let receipt = plan
            .write(
                grant,
                format,
                || {
                    Ok(Fragmented {
                        bytes: &pos,
                        calls: 0,
                        finished: &ended,
                    })
                },
                || {
                    assert!(ended.get());
                    ended.set(false);
                    Ok(Fragmented {
                        bytes: &spo,
                        calls: 23,
                        finished: &ended,
                    })
                },
                &mut result,
            )
            .unwrap();
        assert!(ended.get());
        assert_eq!(receipt.distinct, n);
        assert_eq!(
            receipt.alphabet,
            classic.domain.each_ref().map(Alphabet::len)
        );
        assert_eq!(*stamp.get_or_insert(receipt.stamp), receipt.stamp);
        assert_eq!(receipt.pos_records, rows.len() as u64);
        assert_eq!(receipt.spo_records, rows.len() as u64);
        assert_eq!(receipt.size, expected_size);
        assert_eq!(result, expected);
        assert_eq!(receipt.projected, classic.bands.is_forked());
        if let Some(previous) = &bill {
            assert_eq!(previous, &receipt.inventory);
        }
        bill = Some(receipt.inventory);
    }
    let index = Relation::open(&expected).unwrap();
    for order in ORDERS {
        let mut observed = vec![];
        index.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
            observed.push(row);
            true
        });
        sorted.sort_unstable_by_key(|row| order.map(|i| row[i]));
        assert_eq!(observed, sorted);
    }
    classic.bands.is_forked()
}

#[test]
fn fragmented_duplicate_streams_match_classic_bytes_and_all_orders() {
    assert!(!compare(vec![]));
    assert!(!compare(vec![[0; 3], [0; 3]]));
    let hi = u64::MAX;
    compare(vec![
        [0, hi, hi],
        [hi, 0, hi],
        [1, 2, 3],
        [hi, hi, 0],
        [hi, hi, 0],
        [0, hi, 0],
        [0, hi, hi],
    ]);
    let rows: Vec<_> = (0..152)
        .flat_map(|i| (0..35).map(move |j| [i, ((i % 5) << 60) | (j % 3), j]))
        .collect();
    assert!(compare(rows));
}

#[test]
fn each_rank_mode_validates_holes_and_offsets_across_tags() {
    let mut ids = vec![];
    for t in 0..16 {
        for i in 0..(if t % 3 == 0 { 0 } else { 321 }) {
            ids.push((t << 60) | (i * (1 + t % 5)));
        }
    }
    ids.push(u64::MAX);
    let ranks = Ranks::new(&ids);
    for t in 0..16 {
        for i in 0..1620 {
            let value = (t << 60) | i;
            assert_eq!(ranks.find(value).ok(), ids.binary_search(&value).ok());
        }
    }
    assert_eq!(ranks.find(u64::MAX).unwrap(), ids.len() - 1);
}

#[test]
fn recycled_low_plane_is_exact_across_word_boundaries() {
    for shift in [0, 1, 3, 6, 15, 22, 33, 54] {
        let gap = 1u64 << shift;
        let data: Vec<_> = (0..521u64)
            .map(|i| [i * gap + i / 7, 5, 9009 + i * gap + i / 13])
            .collect();
        compare(data);
    }
}

fn run(n: usize, s: usize, pos: &[u8], spo: &[u8]) -> io::Result<Receipt> {
    Builder::new(n, s)?.write(
        u64::MAX,
        Pos::Physical,
        || Ok(pos),
        || Ok(spo),
        &mut io::sink(),
    )
}

#[test]
fn reject_order_truncation_count_coverage_and_same_histogram_disagreement() {
    let (pos, spo) = tapes(vec![[1, 0, 7], [2, 1, 9], [3, 1, 10]], Pos::Physical);
    for i in 0..spo.len() {
        assert!(run(3, 3, &pos[..i], &spo).is_err());
        assert!(run(3, 3, &pos, &spo[..i]).is_err());
    }
    assert!(run(3, 3, &pos, &spo).is_ok());
    for (n, s) in [(2, 3), (4, 3), (3, 2)] {
        assert!(run(n, s, &pos, &spo).is_err());
    }
    let mut bad = pos.clone();
    bad.rotate_right(24);
    assert!(run(3, 3, &bad, &spo).is_err());
    let mut bad = spo.clone();
    bad.rotate_left(24);
    assert!(run(3, 3, &pos, &bad).is_err());
    for (at, x) in [(8, 1), (8, 3), (16, 8), (16, 9), (24, 4)] {
        let mut bad = spo.clone();
        bad[at] = x;
        assert!(run(3, 3, &pos, &bad).is_err());
    }
    let (_, different) = tapes(vec![[1, 0, 10], [2, 1, 9], [3, 1, 7]], Pos::Physical);
    assert_eq!(
        run(3, 3, &pos, &different).unwrap_err().to_string(),
        "ordered feeds disagree"
    );
    let (_, dupes) = tapes(
        vec![[1, 0, 7], [1, 0, 7], [2, 1, 9], [3, 1, 10]],
        Pos::Physical,
    );
    assert_eq!(run(3, 3, &pos, &dupes).unwrap().spo_records, 4);
}

#[test]
fn field_limits_and_low_grant_refuse_before_allocations() {
    assert!(Builder::new(O_LIMIT + 1, 1).is_err());
    assert!(Builder::new(1, 0).is_err());
    for n in [0, 1, 1_253_567_798, O_LIMIT] {
        let plan = Builder::new(n, 92_498_623).unwrap();
        let bytes = plan.array_bytes().into_iter().max().unwrap();
        let absent = || -> io::Result<io::Empty> { panic!("reader opened") };
        assert_eq!(
            plan.write(bytes - 1, Pos::Physical, absent, absent, &mut io::sink())
                .unwrap_err()
                .kind(),
            io::ErrorKind::OutOfMemory
        );
        if n == 1_253_567_798 {
            assert!(bytes < 20u64 << 30);
        }
    }
    let rows = (0..=P_LIMIT).map(|i| [1, i as u64, 9]).collect();
    let (pos, spo) = tapes(rows, Pos::Physical);
    let n = P_LIMIT * 24;
    assert_eq!(
        run(P_LIMIT, 1, &pos[..n], &spo[..n]).unwrap().groups,
        P_LIMIT
    );
    assert!(run(P_LIMIT + 1, 1, &pos, &spo).is_err());
}

#[test]
fn role_spans_preserve_recycled_pipe_and_contiguous_writer_bytes() {
    let rows: Vec<_> = (0..257u64)
        .map(|i| {
            let key = if i < 128 {
                i * 13
            } else {
                u64::MAX - (256 - i) * 13
            };
            [key, (i % 17) * 3, key]
        })
        .collect();
    compare(rows.clone());
    let index = Relation::residual::<u32>(
        &rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape {
            axis: Orientation::Ternary(None),
            forest: None,
        },
    );
    if std::env::var("TL_SUCCINCT_CUTS").as_deref() == Ok("span") {
        assert!(index.span_savings() > 0);
    }
    let mut bytes = vec![];
    index.write(&mut bytes).unwrap();
    let restored = Relation::open_reader(
        &mut bytes.as_slice(),
        bytes.len(),
        bytes.len() as u64 + (1 << 20),
    )
    .unwrap();
    let mut again = vec![];
    restored.write(&mut again).unwrap();
    assert_eq!(again, bytes);
}

#[test]
fn adaptive_support_streams_retain_the_classic_projection_bytes() {
    let mut rows = vec![];
    for s in 0..1721u64 {
        rows.extend([
            [s, 0, s % 7],
            [s, u64::MAX, 0],
            [s, 1 + s % 127, u64::MAX],
            [s, 1 + s % 127, 0],
        ]);
        if s % 31 == 0 {
            rows.push([s, u64::MAX, 0]);
        }
    }
    compare(rows);
}

mod terminal;
