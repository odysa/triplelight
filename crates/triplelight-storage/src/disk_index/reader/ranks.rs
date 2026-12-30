//! Prefix-relative ranks in a retained V5 order. Range lookup checks the
//! boundary blocks. Only blocks meeting a requested interval are visited
//! afterwards, even when the prefix spans millions of triples.
use super::{BLOCK_ROWS, DiskIndex, TermId, invalid};
use std::{io, ops::Range};

impl DiskIndex<3> {
    pub(crate) fn visit_tail_ranks(
        &self,
        prefix: &[TermId; 2],
        degree: u64,
        ranges: &[Range<u64>],
        check: &dyn Fn(),
        emit: &mut dyn FnMut(u64, TermId),
    ) -> io::Result<bool> {
        if !self.supports_lanes() || self.projected {
            return Ok(false);
        }
        // Reject every malformed interval before producing any result.
        // Sorted disjoint intervals also bound total work by the degree.
        let mut previous = 0;
        for (i, range) in ranges.iter().enumerate() {
            if i.is_multiple_of(256) {
                check();
            }
            if range.start < previous || range.start > range.end || range.end > degree {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "invalid tail ranks",
                ));
            }
            previous = range.end;
        }
        check();
        let span = self.range(prefix)?;
        if span.end.checked_sub(span.start) != Some(degree) || span.end > self.len() {
            return Err(invalid("tail ranks disagree with prefix degree"));
        }

        // The checks above prove span.start + rank < span.end for
        // each requested row. No private cursor or decoded copy survives
        // a callback. Use the same CRC-checked blocks as ordinary scans.
        for range in ranges {
            let mut rank = range.start;
            while rank < range.end {
                check();
                let pos = span.start + rank;
                let block = self.block(pos / BLOCK_ROWS)?;
                let first = pos % BLOCK_ROWS;
                let count = (range.end - rank).min(BLOCK_ROWS - first);
                let rows = block
                    .get(first as usize..(first + count) as usize)
                    .ok_or_else(|| invalid("short block during tail rank read"))?;
                for &[a, b, id] in rows {
                    if [a, b] != *prefix {
                        return Err(invalid("tail rank outside its prefix"));
                    }
                    emit(rank, id);
                    rank += 1;
                }
            }
        }
        check();
        Ok(true)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::block_codec::{Packing, Policy};
    use crate::disk_index::{IndexVersion, write_index_format};
    use std::{
        cell::Cell,
        fs,
        panic::{AssertUnwindSafe, catch_unwind},
    };

    const KEY: [TermId; 2] = [TermId(2), TermId(4)];
    const HEAD: u64 = 17;
    const N: u64 = 35 * BLOCK_ROWS + 61;
    const V5: IndexVersion = IndexVersion::V5(Packing::Standard);

    // An unaligned prefix with unrelated rows in both boundary blocks.
    fn fixture(label: &str, version: IndexVersion, damaged: Option<usize>) -> DiskIndex<3> {
        let path = std::env::temp_dir().join(format!("tl-ranks-{label}-{}", std::process::id()));
        let rows = (0..HEAD + N + 13).map(|i| {
            let key = if i < HEAD {
                3
            } else if i < HEAD + N {
                4
            } else {
                5
            };
            Ok([KEY[0], TermId(key), TermId(7 * i + 1)])
        });
        let mut bytes = Vec::new();
        write_index_format(&mut bytes, HEAD + N + 13, rows, version).unwrap();
        fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        if let Some(block) = damaged {
            bytes[index.blocks[block].offset as usize + 1] ^= 1;
            fs::write(&path, bytes).unwrap();
        }
        fs::remove_file(path).unwrap();
        index
    }

    #[test]
    fn rank_reads_skip_interior_blocks_and_check_touched_blocks() {
        let index = fixture("read", V5, Some(10));
        let cut = 24 * BLOCK_ROWS - HEAD;
        let ranges = [0..1, cut - 1..cut, cut..cut + 1, N - 1..N, N..N];
        let mut hits = Vec::new();
        assert!(
            index
                .visit_tail_ranks(&KEY, N, &ranges, &|| {}, &mut |i, id| hits.push((i, id)))
                .unwrap()
        );
        let expected: Vec<_> = [0, cut - 1, cut, N - 1]
            .map(|i| (i, TermId(7 * (HEAD + i) + 1)))
            .into();
        assert_eq!(hits, expected);
        // The previous request bypassed the damaged interior block.
        // A request touching it must fail, including after a valid rank.
        let at = 10 * BLOCK_ROWS - HEAD;
        hits.clear();
        assert!(
            index
                .visit_tail_ranks(&KEY, N, &[0..1, at..at + 1], &|| {}, &mut |i, id| hits
                    .push((i, id)))
                .is_err()
        );
        assert_eq!(hits, expected[..1]);
    }

    #[test]
    fn rank_bounds_are_checked_before_output() {
        let index = fixture("bounds", V5, None);
        for ranges in [
            [0..2, 1..3],
            [0..1, N..N + 1],
            [1..2, 0..1],
            [0..1, Range { start: 3, end: 2 }],
            [0..0, N..u64::MAX],
        ] {
            let err = index
                .visit_tail_ranks(&KEY, N, &ranges, &|| {}, &mut |_, _| panic!())
                .unwrap_err();
            assert_eq!(err.kind(), io::ErrorKind::InvalidInput);
        }
        let err = index
            .visit_tail_ranks(&KEY, N + 1, &[0..0, 0..1], &|| {}, &mut |_, _| panic!())
            .unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);
        let missing = [TermId(3), TermId(9)];
        assert!(
            index
                .visit_tail_ranks(&missing, 0, &[0..0, 0..0], &|| {}, &mut |_, _| panic!())
                .unwrap()
        );
    }

    #[test]
    fn rank_visits_stop_between_blocks_and_decline_other_formats() {
        let index = fixture("stop", IndexVersion::V5(Packing::Fast), None);
        let seen = Cell::new(0);
        let stopped = catch_unwind(AssertUnwindSafe(|| {
            index
                .visit_tail_ranks(
                    &KEY,
                    N,
                    &[0..0, 0..N],
                    &|| assert_eq!(seen.get(), 0),
                    &mut |_, _| seen.set(seen.get() + 1),
                )
                .unwrap();
        }));
        assert!(stopped.is_err());
        assert_eq!(seen.get(), BLOCK_ROWS - HEAD);
        for version in [IndexVersion::V4, IndexVersion::V6(Policy::All)] {
            let index = fixture("refuse", version, None);
            assert!(
                !index
                    .visit_tail_ranks(&KEY, N, &[0..0, 0..1], &|| {}, &mut |_, _| panic!())
                    .unwrap()
            );
        }
    }
}
