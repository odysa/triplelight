//! One independently buffered object stream per predicate. Runs are
//! already in ascending predicate order, which resolves ties on O.
use super::output::Output;
use super::{mismatch, words::Format, WireWork, SECTION};
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::io::{self, SeekFrom};

const WINDOW: usize = 16384;

struct Cursor {
    next: usize,
    end: usize,
    skip: usize,
    bits: usize,
    word: u128,
    offset: u64,
    limit: u64,
    block: Box<[u8]>,
    position: usize,
}

/// Includes the run descriptor, cursor table and one item in the heap.
pub(super) const PER_RUN: usize =
    WINDOW + size_of::<Cursor>() + size_of::<(u64, usize)>() + size_of::<(u64, usize, usize)>();

impl Cursor {
    fn new(base: u64, layout: Format, first: usize, end: usize) -> Self {
        let at = layout.bits(first);
        let offset = base + (at / 64 * 8) as u64;
        let limit = base + layout.bytes(end);
        let size = WINDOW.min((limit - offset) as usize);
        Self {
            next: first,
            end,
            skip: at % 64,
            bits: 0,
            word: 0,
            offset,
            limit,
            block: vec![0; size].into_boxed_slice(),
            position: size,
        }
    }

    fn read_word(&mut self, input: &mut impl Output, work: &mut WireWork) -> io::Result<u64> {
        if self.position == self.block.len() {
            let n = self.block.len().min((self.limit - self.offset) as usize);
            if n == 0 {
                return Err(mismatch());
            }
            input.seek(SeekFrom::Start(self.offset))?;
            // A short final read is right-aligned to keep the same end test.
            self.position = self.block.len() - n;
            input.read_exact(&mut self.block[self.position..])?;
            self.offset += n as u64;
            work.refills += 1;
            work.object_reads += n as u64;
        }
        let i = self.position;
        self.position += 8;
        Ok(u64::from_le_bytes(self.block[i..i + 8].try_into().unwrap()))
    }
    fn pop(
        &mut self,
        input: &mut impl Output,
        layout: Format,
        work: &mut WireWork,
    ) -> io::Result<Option<(u64, usize)>> {
        if self.next == self.end {
            return Ok(None);
        }
        let need = self.skip + layout.bits(1);
        while self.bits < need {
            self.word |= (self.read_word(input, work)? as u128) << self.bits;
            self.bits += 64;
        }
        let object = layout.recover(self.word >> self.skip)?;
        self.word >>= need;
        self.bits -= need;
        self.skip = 0;
        self.next += 1;
        Ok(Some((object, self.next - 1)))
    }
}

fn append(file: &mut impl Output, output: &mut Vec<u8>) -> io::Result<()> {
    file.seek(SeekFrom::End(0))?;
    file.write_all(output)?;
    output.clear();
    Ok(())
}

pub(super) fn opposite(
    file: &mut impl Output,
    base: u64,
    len: usize,
    runs: &[(u64, usize)],
    layout: Format,
    work: &mut WireWork,
) -> io::Result<()> {
    let reverse = Format::new(0, len.saturating_sub(1) as u64);
    let mut output = Vec::with_capacity(SECTION + 32);
    reverse.header(len, &mut output)?;
    let mut keys = reverse.writer();
    let mut cursors = Vec::with_capacity(runs.len());
    let mut heap = BinaryHeap::with_capacity(runs.len());
    for (i, &(_, start)) in runs.iter().enumerate() {
        let end = runs.get(i + 1).map_or(len, |&(_, end)| end);
        let mut cursor = Cursor::new(base, layout, start, end);
        let (o, at) = cursor.pop(file, layout, work)?.ok_or_else(mismatch)?;
        heap.push(Reverse((o, i, at)));
        cursors.push(cursor);
    }
    while let Some(Reverse((_, i, at))) = heap.pop() {
        keys.push(at as u64, &mut output)?;
        if output.len() >= SECTION {
            append(file, &mut output)?;
        }
        if let Some((o, j)) = cursors[i].pop(file, layout, work)? {
            heap.push(Reverse((o, i, j)));
        }
    }
    keys.finish(&mut output)?;
    append(file, &mut output)
}
