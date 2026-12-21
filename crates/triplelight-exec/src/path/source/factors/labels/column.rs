//! A packed subject-to-label map. One ordered scan appends nonempty
//! endpoint sets. Subject membership and bitmap rank are independent of
//! singleton, multi-label and guard encoding at the resulting ordinal.
mod low;
use crate::{id_hash::IdState, model::TermId};
use low::Low;
use std::hash::BuildHasher;

const ABSENT: u32 = u32::MAX;
const PASSES: u16 = 1 << 15;
const FIRST_SET: usize = 128;
const ESCAPE: u8 = 127;
const BLOCK: usize = 64;
const SHIFT: u32 = 9;
type Bits = [u64; 8];

struct Page {
    number: u64,
    first: u32,
    words: [u64; 4],
}

enum Pages {
    Sparse {
        count: usize,
        slots: usize,
    },
    Span {
        base: u64,
        count: usize,
    },
    Low {
        base: u64,
        count: usize,
        groups: usize,
        n: usize,
    },
}

impl Pages {
    fn bytes(&self) -> u64 {
        match *self {
            Self::Sparse { count, slots } => {
                count as u64 * size_of::<Page>() as u64 + slots as u64 * size_of::<u32>() as u64
            }
            Self::Low { groups, n, .. } => Low::bytes(groups, n),
            Self::Span { count, .. } => {
                count as u64 * size_of::<Bits>() as u64
                    + (count as u64 + 1) * size_of::<u32>() as u64
            }
        }
    }
}

/// All heap capacities are fixed before the producer opens either scan.
/// A large sparse domain or many multivalued subjects can decline the plan.
pub(super) struct Layout {
    n: usize,
    pages: Pages,
    sets: usize,
    narrow: bool,
}

impl Layout {
    pub(super) fn plan(rows: u64) -> Option<Self> {
        let n = usize::try_from(rows).ok()?;
        if n == 0 || n >= ABSENT as usize {
            return None;
        }
        let count = n.min(n.div_ceil(6) + 256);
        let slots = count.checked_mul(2)?.checked_next_power_of_two()?;
        Some(Self {
            n,
            pages: Pages::Sparse { count, slots },
            sets: n.min(PASSES as usize - FIRST_SET),
            narrow: false,
        })
    }

    /// Bound the exact occupied range without a second pass or a term ID
    /// assumption. An outlying key, including a distinct RDF kind, keeps
    /// the original sparse layout. Never reserve more directory bytes.
    pub(super) fn fit_span(&mut self, mut seek: impl FnMut(TermId) -> Option<TermId>) {
        let Some(first) = seek(TermId(0)) else {
            return;
        };
        let base = first.0 >> SHIFT;
        let limit = (self.pages.bytes() - size_of::<u32>() as u64)
            / (size_of::<Bits>() + size_of::<u32>()) as u64;
        if limit == 0 {
            return;
        }
        let end = base + limit;
        let mut lo = base;
        let mut hi = end.min((u64::MAX >> SHIFT) + 1);
        if hi <= (u64::MAX >> SHIFT) && seek(TermId(hi << SHIFT)).is_some() {
            return;
        }
        // lo contains a key. All keys precede hi, even at u64::MAX.
        while hi - lo > 1 {
            let mid = lo + (hi - lo) / 2;
            if let Some(next) = seek(TermId(mid << SHIFT)) {
                lo = next.0 >> SHIFT;
            } else {
                hi = mid;
            }
        }
        self.pages = Pages::Span {
            base,
            count: (hi - base) as usize,
        };
    }

    /// A sparse span may spend most of its budget on zeros. Use the
    /// already verified span when sorted byte slices cost fewer bytes.
    pub(super) fn fit_low(&mut self) {
        if let Pages::Span { base, count } = self.pages
            && let Some(groups) = Low::groups(count)
            && Low::bytes(groups, self.n) < self.pages.bytes()
        {
            self.pages = Pages::Low {
                base,
                count,
                groups,
                n: self.n,
            };
        }
    }

    pub(super) fn low_groups(&self) -> usize {
        if let Pages::Low { groups, .. } = self.pages {
            groups
        } else {
            0
        }
    }

    pub(super) fn fit_bytes(&mut self, width: usize) {
        // Rank 127 is reserved for an exception. Each block has one
        // checkpoint. Compare worst cases before narrowing the column.
        self.narrow =
            width <= ESCAPE as usize && self.n > self.n.div_ceil(BLOCK) * size_of::<u16>();
    }

    pub(super) fn span_pages(&self) -> usize {
        match self.pages {
            Pages::Sparse { .. } => 0,
            Pages::Span { count, .. } | Pages::Low { count, .. } => count,
        }
    }

    pub(super) fn code_width(&self) -> u64 {
        if self.narrow { 1 } else { 2 }
    }

    pub(super) fn bytes(&self) -> u64 {
        self.pages.bytes()
            + self.n as u64 * self.code_width()
            + self.sets as u64 * size_of::<u128>() as u64
            + if self.narrow {
                self.n.div_ceil(BLOCK) as u64 * size_of::<u16>() as u64
            } else {
                0
            }
    }

    pub(super) fn allocate(self, mut check: impl FnMut()) -> Option<Column> {
        let directory = match self.pages {
            Pages::Sparse { count, slots } => Directory::Sparse {
                pages: reserve(count)?,
                slots: filled(slots, ABSENT, &mut check)?,
                hash: IdState::default(),
            },
            Pages::Low { base, count, n, .. } => {
                Directory::Low(Low::allocate(base, count, n, &mut check)?)
            }
            Pages::Span { base, count } => Directory::Span {
                base,
                words: filled(count, [0; 8], &mut check)?,
                offsets: filled(count + 1, 0, &mut check)?,
            },
        };
        let codes = if self.narrow {
            Codes::Narrow {
                bytes: reserve(self.n)?,
                prefix: reserve(self.n.div_ceil(BLOCK))?,
            }
        } else {
            Codes::Wide(reserve(self.n)?)
        };
        Some(Column {
            directory,
            codes,
            sets: reserve(self.sets)?,
            last: None,
        })
    }
}

fn reserve<T>(n: usize) -> Option<Vec<T>> {
    let mut v = Vec::new();
    v.try_reserve_exact(n).ok()?;
    // Spare capacity must never extend the rank or guard-bit limits.
    (v.capacity() == n).then_some(v)
}

fn filled<T: Copy>(n: usize, value: T, check: &mut impl FnMut()) -> Option<Vec<T>> {
    let mut v = reserve(n)?;
    while v.len() < n {
        check();
        v.resize((v.len() + 4096).min(n), value);
    }
    Some(v)
}

enum Directory {
    Low(Low),
    Sparse {
        pages: Vec<Page>,
        slots: Vec<u32>,
        hash: IdState,
    },
    Span {
        base: u64,
        words: Vec<Bits>,
        offsets: Vec<u32>,
    },
}

fn slot(pages: &[Page], slots: &[u32], hash: &IdState, number: u64) -> usize {
    let mut slot = hash.hash_one(number) as usize & (slots.len() - 1);
    loop {
        let i = slots[slot];
        if i == ABSENT || pages[i as usize].number == number {
            return slot;
        }
        slot = (slot + 1) & (slots.len() - 1);
    }
}

fn span_index(base: u64, id: TermId) -> Option<usize> {
    usize::try_from((id.0 >> SHIFT).checked_sub(base)?).ok()
}

fn population(words: &[u64]) -> u32 {
    words.iter().map(|v| v.count_ones()).sum()
}

impl Directory {
    fn insert(&mut self, id: TermId, rank: u32) -> Option<()> {
        let bit = 1 << (id.0 & 63);
        let word = (id.0 >> 6) as usize;
        match self {
            Self::Low(low) => return low.append(id, rank),
            Self::Sparse { pages, slots, hash } => {
                let number = id.0 >> 8;
                if pages.last().is_none_or(|page| page.number != number) {
                    if pages.len() == pages.capacity() {
                        return None;
                    }
                    let i = slot(pages, slots, hash, number);
                    debug_assert_eq!(slots[i], ABSENT);
                    slots[i] = pages.len() as u32;
                    pages.push(Page {
                        number,
                        first: rank,
                        words: [0; 4],
                    });
                }
                pages.last_mut()?.words[word & 3] |= bit;
            }
            Self::Span {
                base,
                words,
                offsets,
            } => {
                let i = span_index(*base, id)?;
                let page = words.get_mut(i)?;
                // Adjacent occupied pages share one boundary. With gaps
                // only the boundaries next to occupied pages are needed.
                if offsets[i + 1] == 0 {
                    offsets[i] = rank;
                }
                offsets[i + 1] = rank + 1;
                page[word & 7] |= bit;
            }
        }
        Some(())
    }

    fn rank(&self, id: TermId) -> Option<usize> {
        let (words, first, end): (&[u64], _, _) = match self {
            Self::Low(low) => return low.rank(id),
            Self::Sparse { pages, slots, hash } => {
                let i = slots[slot(pages, slots, hash, id.0 >> 8)];
                let page = pages.get(i as usize)?;
                (&page.words, page.first, 0)
            }
            Self::Span {
                base,
                words,
                offsets,
            } => {
                let i = span_index(*base, id)?;
                (words.get(i)?, offsets[i], offsets[i + 1])
            }
        };
        let word = (id.0 >> 6) as usize & (words.len() - 1);
        let bit = 1 << (id.0 & 63);
        let mask = words[word];
        if mask & bit == 0 {
            return None;
        }
        // Count toward the nearer boundary. In a 512-bit span the
        // inclusive suffix costs at most four popcounts, as does a prefix.
        let rank = if word < 4 {
            first + population(&words[..word]) + (mask & (bit - 1)).count_ones()
        } else {
            end - population(&words[word + 1..]) - (mask & !(bit - 1)).count_ones()
        };
        Some(rank as usize)
    }
}

enum Codes {
    Wide(Vec<u16>),
    Narrow { bytes: Vec<u8>, prefix: Vec<u16> },
}

impl Codes {
    fn ordinal(&self) -> Option<u32> {
        let (len, capacity) = match self {
            Self::Wide(codes) => (codes.len(), codes.capacity()),
            Self::Narrow { bytes, .. } => (bytes.len(), bytes.capacity()),
        };
        (len < capacity).then_some(len as u32)
    }

    fn push(&mut self, code: usize, prior_sets: usize) {
        match self {
            Self::Wide(codes) => codes.push(code as u16),
            Self::Narrow { bytes, prefix } => {
                if bytes.len().is_multiple_of(BLOCK) {
                    prefix.push(prior_sets as u16);
                }
                bytes.push(if code < FIRST_SET { code as u8 } else { ESCAPE });
            }
        }
    }

    fn mark(&mut self, i: usize) {
        match self {
            Self::Wide(codes) => codes[i] |= PASSES,
            Self::Narrow { bytes, .. } => bytes[i] |= 1 << 7,
        }
    }

    fn get(&self, i: usize, guarded: bool) -> Option<usize> {
        match self {
            Self::Wide(codes) => {
                let code = codes[i];
                (!guarded || code & PASSES != 0).then_some((code & !PASSES) as usize)
            }
            Self::Narrow { bytes, prefix } => {
                let code = bytes[i];
                if guarded && code & (1 << 7) == 0 {
                    return None;
                }
                let rank = code & ESCAPE;
                if rank < ESCAPE {
                    Some(rank as usize)
                } else {
                    // Exceptions and masks share scan order. Count only
                    // earlier escapes in this block, ignoring guard bits.
                    let block = i / BLOCK;
                    let prior = bytes[block * BLOCK..i]
                        .iter()
                        .filter(|&&b| b & ESCAPE == ESCAPE)
                        .count();
                    Some(FIRST_SET + prefix[block] as usize + prior)
                }
            }
        }
    }
}

pub(super) struct Column {
    directory: Directory,
    codes: Codes,
    sets: Vec<u128>,
    last: Option<TermId>,
}

impl Column {
    pub(super) fn append(&mut self, id: TermId, labels: u128) -> Option<()> {
        if labels == 0 || self.last.is_some_and(|last| last.0 >= id.0) {
            return None;
        }
        let ordinal = self.codes.ordinal()?;
        let code = if labels.is_power_of_two() {
            let rank = labels.trailing_zeros() as usize;
            if matches!(self.codes, Codes::Narrow { .. }) && rank >= ESCAPE as usize {
                return None;
            }
            rank
        } else {
            if self.sets.len() == self.sets.capacity() {
                return None;
            }
            self.sets.len() + FIRST_SET
        };
        self.directory.insert(id, ordinal)?;
        self.codes.push(code, self.sets.len());
        if code >= FIRST_SET {
            self.sets.push(labels);
        }
        self.last = Some(id);
        Some(())
    }

    pub(super) fn mark(&mut self, id: TermId) {
        if let Some(i) = self.directory.rank(id) {
            self.codes.mark(i);
        }
    }

    pub(super) fn get(&self, id: TermId, guarded: bool) -> u128 {
        let Some(i) = self.directory.rank(id) else {
            return 0;
        };
        let Some(value) = self.codes.get(i, guarded) else {
            return 0;
        };
        if value < FIRST_SET {
            1 << value
        } else {
            self.sets[value - FIRST_SET]
        }
    }
}
