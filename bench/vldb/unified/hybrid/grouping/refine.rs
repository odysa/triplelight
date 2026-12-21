//! Refine object classes in SPO order without an object-sorted edge array.
//!
//! Two seen objects have equal labels exactly when their incident (S,P)
//! prefixes agree. One input SP group can only split a class into the
//! touched subset and its complement. Objects reached for the first time
//! form one extra class. Labels own counts and one temporary transition.
//! No hash of a neighborhood or persistent transition table is needed.
use super::{Build, Directory, Triple};
mod bands;
use bands::Bands;
use std::collections::HashMap;

const NONE: u32 = u32::MAX;

struct Cell {
    count: u32,
    stamp: u32,
    child: u32,
}

#[derive(Default)]
struct Partition {
    cells: Vec<Cell>,
    free: Option<u32>,
}

impl Partition {
    fn fresh(&mut self) -> u32 {
        let cell = Cell {
            count: 0,
            stamp: NONE,
            child: NONE,
        };
        if let Some(id) = self.free {
            let dead = &mut self.cells[id as usize];
            debug_assert_eq!(dead.count, 0);
            self.free = (dead.child != NONE).then_some(dead.child);
            *dead = cell;
            id
        } else {
            let id = self.cells.len() as u32;
            self.cells.push(cell);
            id
        }
    }

    fn touch(&mut self, old: &mut u32, stamp: u32, unseen: &mut Option<u32>) {
        let child = if *old == NONE {
            *unseen.get_or_insert_with(|| self.fresh())
        } else {
            let id = *old as usize;
            if self.cells[id].stamp != stamp {
                // Only an unsplit singleton is final. A singleton left by
                // earlier touches in this group still has to follow them.
                if self.cells[id].count == 1 {
                    return;
                }
                let child = self.fresh();
                self.cells[id].stamp = stamp;
                self.cells[id].child = child;
            }
            let parent = &mut self.cells[id];
            let child = parent.child;
            parent.count -= 1;
            if parent.count == 0 {
                // Later objects in this SP group can no longer carry this
                // label. Each distinct object occurs at most once per group.
                parent.child = self.free.replace(*old).unwrap_or(NONE);
            }
            child
        };
        self.cells[child as usize].count += 1;
        *old = child;
    }
}

enum Labels {
    Direct { base: u64, slots: Vec<u32> },
    Bands(Box<Bands>),
    Sparse(HashMap<u64, u32>),
}

impl Labels {
    fn new(input: &[Triple], mode: Build) -> Self {
        if matches!(mode, Build::Bands | Build::Ranked) {
            if let Some(slots) = Bands::build(input, matches!(mode, Build::Ranked)) {
                return Self::Bands(Box::new(slots));
            }
        } else if matches!(mode, Build::Refine) && !input.is_empty() {
            let (lo, hi) = input.iter().fold((u64::MAX, 0), |(lo, hi), row| {
                (lo.min(row[2]), hi.max(row[2]))
            });
            if hi - lo < input.len() as u64 {
                return Self::Direct {
                    base: lo,
                    slots: vec![NONE; (hi - lo) as usize + 1],
                };
            }
        }
        Self::Sparse(HashMap::new())
    }

    fn visit(&self, mut f: impl FnMut(u64, usize)) {
        match self {
            Self::Direct { base, slots } => {
                for (i, &label) in slots.iter().enumerate() {
                    if label != NONE {
                        f(base + i as u64, label as usize);
                    }
                }
            }
            Self::Bands(slots) => slots.visit(f),
            Self::Sparse(labels) => {
                for (&key, &label) in labels {
                    f(key, label as usize);
                }
            }
        }
    }

    fn entry(&mut self, id: u64) -> &mut u32 {
        match self {
            Self::Direct { base, slots } => &mut slots[(id - *base) as usize],
            Self::Bands(slots) => slots.slot_mut(id),
            Self::Sparse(map) => map.entry(id).or_insert(NONE),
        }
    }

    fn get(&self, id: u64) -> u32 {
        match self {
            Self::Direct { base, slots } => slots[(id - *base) as usize],
            Self::Bands(slots) => slots.slot(id),
            Self::Sparse(map) => map[&id],
        }
    }
}

fn classes(input: &[Triple], removed: &[u64], mode: Build) -> (Labels, usize) {
    let mut partition = Partition::default();
    let mut labels = Labels::new(input, mode);
    let mut offset = 0;
    for group in input.chunk_by(|a, b| a[..2] == b[..2]) {
        let mut unseen = None;
        for (i, &[_, _, o]) in group.iter().enumerate() {
            let rank = offset + i;
            if (i == 0 || group[i - 1][2] != o) && removed[rank / 64] >> (rank % 64) & 1 == 0 {
                partition.touch(labels.entry(o), offset as u32, &mut unseen);
            }
        }
        offset += group.len();
    }
    (labels, partition.cells.len())
}

pub(super) fn objects(input: &[Triple], removed: &mut [u64], mode: Build) -> Directory {
    let (labels, n) = classes(input, removed, mode);
    let mut first = vec![u64::MAX; n];
    labels.visit(|o, i| first[i] = first[i].min(o));
    let mut aliases = Vec::new();
    labels.visit(|o, i| {
        if first[i] != o {
            aliases.push((o, first[i]));
        }
    });
    if !aliases.is_empty() {
        for (i, &[_, _, o]) in input.iter().enumerate() {
            if (i == 0 || input[i] != input[i - 1])
                && removed[i / 64] >> (i % 64) & 1 == 0
                && first[labels.get(o) as usize] != o
            {
                removed[i / 64] |= 1 << (i % 64);
            }
        }
    }
    if matches!(labels, Labels::Sparse(_)) {
        aliases.sort_unstable();
    }
    drop(labels);
    drop(first);
    Directory::build(&aliases)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_four_by_four_incidence_stream_has_exact_classes() {
        // Duplicates and high IDs exercise both direct and sparse labels.
        // Identical roles can split, consume all members, then recycle the old label
        // while still inside one group. Every prefix occurs in this enumeration.
        for mask in 0u32..=65535 {
            let mut rows = Vec::new();
            let mut expected = [0u32; 4];
            for group in 0..4 {
                for (o, bits) in expected.iter_mut().enumerate() {
                    if mask & (1 << (4 * group + o)) != 0 {
                        *bits |= 1 << group;
                        let row = [group as u64 / 2, group as u64 % 2, u64::MAX - 3 + o as u64];
                        rows.extend_from_slice(&[row, row]);
                    }
                }
            }
            for mode in [Build::Refine, Build::Sparse, Build::Bands, Build::Ranked] {
                let (labels, high) = classes(&rows, &[0], mode);
                let mut seen = [None; 4];
                labels.visit(|value, slot| seen[(value - (u64::MAX - 3)) as usize] = Some(slot));
                assert!(high <= expected.iter().filter(|&&n| n > 0).count());
                for i in 0..4 {
                    assert_eq!(seen[i].is_none(), expected[i] == 0);
                    for j in 0..4 {
                        assert_eq!(seen[i] == seen[j], expected[i] == expected[j], "{mask}");
                    }
                }
            }
        }
    }

    #[test]
    fn overlapping_duplicate_group_filters_have_identical_class_owners() {
        for bits in 0u64..256 {
            let rows: Vec<_> = (0..8).map(|i| [i / 4, 7, i % 4]).collect();
            let mut reference = [bits];
            let projection = super::super::partition(
                &rows,
                2,
                &mut reference,
                true,
                8 - bits.count_ones() as usize,
            );
            let mut observed = [bits];
            let direct = objects(&rows, &mut observed, Build::Ranked);
            assert_eq!(observed, reference);
            let mut work = crate::contract::Work::default();
            for o in 0..4 {
                assert_eq!(
                    projection.representative(o, &mut work),
                    direct.representative(o, &mut work)
                );
            }
        }
    }
}
