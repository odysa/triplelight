//! Directory-only costing. A directory fence is the exact last key of a
//! block, so at most the two boundary blocks have uncertain cardinality.
use super::{BLOCK_ROWS, BlockMeta, DiskIndex, Format, TermId, shared};
use triplelight_core::storage::{Encoding, PrefixProfile};

impl DiskIndex<3> {
    pub(crate) fn prefix_profile(&self, prefix: &[TermId]) -> Option<PrefixProfile> {
        let k = prefix.len();
        if k > 3 {
            return None;
        }
        let fences = &self.last_keys;
        let start = fences.partition_point(|key| &key[..k] < prefix);
        let after = fences.partition_point(|key| &key[..k] <= prefix);
        // The block whose last key first exceeds the prefix might also
        // contain matches. No later block can. A full key is unique.
        let boundary = after < fences.len() && (k < 3 || start == after);
        let end = after + usize::from(boundary);
        let at = |i: usize| (i as u64).saturating_mul(BLOCK_ROWS).min(self.rows);
        let covered = at(end) - at(start);
        let bounds = if k == 0 {
            (self.rows, self.rows)
        } else {
            // The first matching fence guarantees at least its own row,
            // and all rows through the last matching fence have this prefix.
            let lower = if start == after {
                0
            } else {
                at(after) - at(start + 1) + 1
            };
            let upper = covered - u64::from(boundary);
            (lower, if k == 3 { upper.min(1) } else { upper })
        };
        let encoding = match self.codec {
            None => Encoding::Raw,
            Some(Format::Adaptive | Format::Stratified | Format::Lagged) => Encoding::Adaptive,
            Some(Format::Rotated(_)) if self.legacy_sha256.is_none() => Encoding::Packed,
            Some(_) => Encoding::Legacy,
        };
        let blocks = &self.blocks[start..end];
        let (local, references, sampled) = self.footprint(blocks);
        Some(PrefixProfile::new(
            encoding,
            bounds,
            blocks.len() as u64,
            covered,
            local,
            references,
            self.osp.is_some(),
            sampled,
        ))
    }

    fn footprint(&self, blocks: &[BlockMeta]) -> (u64, u64, bool) {
        let Some(last) = blocks.last() else {
            return (0, 0, false);
        };
        if !self.projected {
            return (
                last.offset - blocks[0].offset + u64::from(last.length),
                0,
                false,
            );
        }
        // A projection maps logical slots to arbitrary physical positions.
        // Inspect at most 64 descriptors. Each observation represents its
        // own stratum, including a possibly shorter last one.
        let strata = blocks.len().min(64);
        let (mut bytes, mut references) = (0, 0);
        let split = |i: usize| ((i as u64 * blocks.len() as u64) / strata as u64) as usize;
        for i in 0..strata {
            let begin = split(i);
            let end = split(i + 1);
            let length = blocks[begin + (end - begin) / 2].length;
            let weight = (end - begin) as u64;
            bytes += weight * u64::from(length);
            if length as usize == shared::REFERENCE {
                references += weight;
            }
        }
        (bytes, references, strata < blocks.len())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::{
        IndexVersion, Packing, Policy, transpose_pos, write_index, write_index_format,
        write_index_v2,
    };
    use std::fs::{self, File};

    #[test]
    fn bounds_and_bytes_survive_unreadable_payloads() {
        let path = std::env::temp_dir().join(format!("rdf-profile-{}", std::process::id()));
        for n in [0, 1, 255, 256, 257, 512, 513, 1753] {
            let rows: Vec<_> = (0..n)
                .map(|i| [1 + i / 777, 1 + i / 257, i * 2 + 2].map(TermId))
                .collect();
            for (format, expected) in [
                (None, Encoding::Raw),
                (Some(IndexVersion::V3), Encoding::Legacy),
                (Some(IndexVersion::V4), Encoding::Legacy),
                (Some(IndexVersion::V5(Packing::Standard)), Encoding::Packed),
                (Some(IndexVersion::V6(Policy::All)), Encoding::Adaptive),
            ] {
                let f = File::create(&path).unwrap();
                if let Some(version) = format {
                    write_index_format(f, n, rows.iter().copied().map(Ok), version).unwrap();
                } else {
                    write_index_v2(f, rows.iter().copied()).unwrap();
                }
                let index = DiskIndex::<3>::open(&path).unwrap();
                // No payload reads, including boundary blocks, on this call.
                File::create(&path).unwrap();
                let total = index.prefix_profile(&[]).unwrap();
                assert_eq!(total.row_bounds(), (n, n));
                assert_eq!(total.blocks(), n.div_ceil(BLOCK_ROWS));
                assert_eq!(total.decoded_rows(), n);
                assert_eq!(total.encoding(), expected);
                assert_eq!(total.references(), 0);
                assert!(!total.shared() && !total.sampled());
                assert_eq!(
                    total.local_bytes(),
                    index
                        .blocks
                        .iter()
                        .map(|m| u64::from(m.length))
                        .sum::<u64>()
                );
                assert!(index.prefix_profile(&[TermId(1); 4]).is_none());
                for &row in rows.iter().chain(&[[TermId(0); 3], [TermId(u64::MAX); 3]]) {
                    for k in 1..=3 {
                        let mut probe = row;
                        for _ in 0..2 {
                            let prefix = &probe[..k];
                            let first = rows.partition_point(|key| &key[..k] < prefix);
                            let last = rows.partition_point(|key| &key[..k] <= prefix);
                            let matches = (last - first) as u64;
                            let profile = index.prefix_profile(prefix).unwrap();
                            let (lo, hi) = profile.row_bounds();
                            assert!(
                                (lo..=hi).contains(&matches),
                                "{prefix:?}: {profile:?}, actual={matches}"
                            );
                            assert!(hi <= profile.decoded_rows());
                            if k == 3 {
                                assert!(hi <= 1)
                            }
                            probe[k - 1].0 = probe[k - 1].0.saturating_sub(1);
                        }
                    }
                }
                if n > 0 {
                    assert!(index.get(0).is_err())
                }
            }
        }
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn projected_descriptors_and_bounded_sampling() {
        let dir = std::env::temp_dir().join(format!("rdf-profile-pos-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let n = 87 * BLOCK_ROWS + 13;
        for (name, order) in [("pso", [0, 2, 1]), ("osp", [1, 2, 0])] {
            let rows = (1..n as usize + 1).map(|i| order.map(|j: usize| TermId([1, 2, i as u64][j])));
            write_index(File::create(dir.join(name)).unwrap(), rows).unwrap();
        }
        for share in [false, true] {
            transpose_pos(&dir, share, 1 << 20).unwrap().unwrap();
            let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
            let all = index.prefix_profile(&[TermId(1)]).unwrap();
            assert_eq!(all.row_bounds(), (n - BLOCK_ROWS + 1, n));
            assert_eq!(all.references(), if share { all.blocks() } else { 0 });
            assert!(all.sampled());
            assert_eq!(all.shared(), share);
            if share {
                assert_eq!(all.local_bytes(), all.blocks() * shared::REFERENCE as u64);
            }
            let point = index.prefix_profile(&[1, 2, 511].map(TermId)).unwrap();
            assert!(!point.sampled());
            assert_eq!(point.blocks(), 1);
            assert_eq!(point.references(), u64::from(share));
            assert_eq!(point.local_bytes(), u64::from(index.blocks[1].length));
            fs::remove_file(dir.join("pos")).unwrap();
        }
        fs::remove_dir_all(dir).unwrap();
    }
}
