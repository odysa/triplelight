//! Sort one integer per edge whenever the local object span leaves
//! enough low bits for a subject rank. A source ordinal fits otherwise.
use super::{BuildBill, Domain, SortPlan};
use crate::{
    adaptive::{bands::Bands, packed::Packed, Policy},
    contract::Triple,
};

enum Keys {
    Short(Vec<u16>),
    Word(Vec<u32>),
    Long(Vec<u64>),
    Indirect(Vec<u64>),
}

pub(super) struct Slots {
    base: u64,
    shift: usize,
    keys: Keys,
}

impl Slots {
    pub(super) fn new(d: &Domain, plan: SortPlan, bill: &mut BuildBill) -> Self {
        let shift = (usize::BITS - (d.rows - 1).leading_zeros()) as usize;
        let bits = 64 - (d.high - d.low).leading_zeros() as usize + shift;
        let n = d.count;
        let (kind, keys) = match plan {
            SortPlan::Ordinal => (3, Keys::Indirect(Vec::with_capacity(n))),
            SortPlan::Fit if bits <= 16 => (0, Keys::Short(Vec::with_capacity(n))),
            SortPlan::Fit if bits <= 32 => (1, Keys::Word(Vec::with_capacity(n))),
            _ if bits <= 64 => (2, Keys::Long(Vec::with_capacity(n))),
            _ => (3, Keys::Indirect(Vec::with_capacity(n))),
        };
        let result = Self {
            base: d.low,
            shift,
            keys,
        };
        bill.slot_rows[kind] += n;
        bill.slot_bytes += result.bytes();
        result
    }

    pub(super) fn bytes(&self) -> usize {
        match &self.keys {
            Keys::Short(v) => 2 * v.capacity(),
            Keys::Word(v) => 4 * v.capacity(),
            Keys::Long(v) | Keys::Indirect(v) => 8 * v.capacity(),
        }
    }

    pub(super) fn push(&mut self, at: usize, row: usize, obj: u64) {
        let code = || ((obj - self.base) << self.shift) | row as u64;
        match &mut self.keys {
            Keys::Short(v) => v.push(code() as u16),
            Keys::Word(v) => v.push(code() as u32),
            Keys::Long(v) => v.push(code()),
            Keys::Indirect(v) => v.push(((at as u64) << 32) | row as u64),
        }
    }

    pub(super) fn assemble(
        self,
        rows: usize,
        source: &[Triple],
        policy: Policy,
        report: impl FnOnce(usize, usize, usize),
    ) -> (Bands, (u64, Packed)) {
        let Self { base, shift, keys } = self;
        let unpack = |key: u64| (base + (key >> shift), (key & ((1 << shift) - 1)) as usize);
        match keys {
            Keys::Short(mut v) => {
                v.sort_unstable();
                Bands::from_objects(rows, &v, |x| unpack(x.into()), policy, report)
            }
            Keys::Word(mut v) => {
                v.sort_unstable();
                Bands::from_objects(rows, &v, |x| unpack(x.into()), policy, report)
            }
            Keys::Long(mut v) => {
                v.sort_unstable();
                Bands::from_objects(rows, &v, unpack, policy, report)
            }
            Keys::Indirect(mut v) => {
                let via = |key: u64| (source[(key >> 32) as usize][2], key as u32 as usize);
                v.sort_unstable_by_key(|&k| via(k));
                Bands::from_objects(rows, &v, via, policy, report)
            }
        }
    }
}
