//! A sparse, paged head-to-queue map. Only the directory grows with
//! the complete image. No page is needed for an empty signature.
use super::{Budget, Failure};

pub(super) const NIL: usize = usize::MAX;
const BLOCK: usize = 128;

pub(super) struct Positions(Vec<Vec<Vec<usize>>>);

impl Positions {
    pub fn new(n: usize, budget: &mut Budget) -> Result<Self, Failure> {
        Ok(Self(budget.blank(n.div_ceil(BLOCK * BLOCK), Vec::new())?))
    }

    pub fn read(&self, key: usize) -> usize {
        self.0[key / (BLOCK * BLOCK)]
            .get(key / BLOCK % BLOCK)
            .and_then(|page| page.get(key % BLOCK))
            .copied()
            .unwrap_or(NIL)
    }

    pub fn replace(&mut self, key: usize, value: usize) {
        debug_assert_ne!(self.read(key), NIL);
        self.0[key / (BLOCK * BLOCK)][key / BLOCK % BLOCK][key % BLOCK] = value;
    }

    pub fn claim(
        &mut self,
        key: usize,
        entry: usize,
        budget: &mut Budget,
    ) -> Result<bool, Failure> {
        let block = &mut self.0[key / (BLOCK * BLOCK)];
        if block.is_empty() {
            *block = budget.blank(BLOCK, Vec::new())?;
        }
        let page = &mut block[key / BLOCK % BLOCK];
        if page.is_empty() {
            *page = budget.blank(BLOCK, NIL)?;
        }
        let cell = &mut page[key % BLOCK];
        if *cell != NIL {
            return Ok(false);
        }
        *cell = entry;
        Ok(true)
    }
}
