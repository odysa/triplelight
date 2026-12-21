//! Assemble the checked dictionary in ID order from independently sorted,
//! front-coded source chunks. Canonical lexical order places literals first.
//! Counting distinct literals supplies the only offset needed to emit the
//! IRI and blank-node ranges before emitting literal IDs from ordinal zero.
mod page;

use super::Translation;
use crate::{
    base_format::MAX_TERM,
    external_build::{bad, ranges},
    lazy_dictionary,
    model::{TermId, id_tag},
};
use std::{
    cmp::Reverse,
    collections::BinaryHeap,
    fs::{self, File, OpenOptions},
    io::{self, Read},
    ops::Range,
    path::{Path, PathBuf},
};

const KINDS: [u64; 3] = [id_tag::IRI, id_tag::BLANK_NODE, id_tag::LITERAL];
const FENCE: usize = 64;
type Bound = [u8; FENCE + 1];

/// Conservative bounds limit metadata even for multi-megabyte terms.
/// A truncated UTF-8 key is between its prefix padded with zero and
/// the same prefix followed by 255. Overlap can only increase.
fn bound(text: &[u8], upper: bool) -> Bound {
    let mut key = [0; FENCE + 1];
    let n = text.len().min(FENCE);
    key[..n].copy_from_slice(&text[..n]);
    if upper && n < text.len() {
        key[FENCE] = 255;
    }
    key
}

struct Entry {
    code: u32,
    start: u32,
    len: u32,
}

impl Entry {
    fn text<'a>(&self, arena: &'a [u8]) -> &'a [u8] {
        let start = self.start as usize;
        &arena[start..start + self.len as usize]
    }
}

struct Run {
    first: Bound,
    last: Bound,
    bytes: Range<u64>,
    rows: usize,
    distinct: u64,
    longest: usize,
}

pub(super) struct Runs {
    path: PathBuf,
    file: File,
    bytes: u64,
    by_kind: [Vec<Run>; 3],
}

pub(super) struct Collector {
    budget: usize,
    tape: Runs,
    arena: Vec<u8>,
    entries: Vec<Entry>,
    page: Vec<u8>,
}

impl Collector {
    pub(super) fn new(parent: &Path, budget: usize) -> io::Result<Self> {
        let path = parent.join(".source.terms");
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create_new(true)
            .open(&path)?;
        let tape = Runs {
            file,
            path,
            bytes: 0,
            by_kind: Default::default(),
        };
        Ok(Self {
            budget,
            tape,
            arena: Vec::new(),
            entries: Vec::new(),
            page: Vec::new(),
        })
    }

    pub(super) fn push(&mut self, code: u32, text: &[u8]) -> io::Result<()> {
        if text.is_empty() || text.len() > MAX_TERM || text.contains(&0) {
            return Err(bad("invalid or oversized encoded RDF term"));
        }
        let next = self.arena.len() + text.len() + (self.entries.len() + 1) * size_of::<Entry>();
        if next > self.budget {
            self.spill()?;
        }
        self.entries.push(Entry {
            code,
            start: self.arena.len() as u32,
            len: text.len() as u32,
        });
        self.arena.extend_from_slice(text);
        Ok(())
    }

    fn spill(&mut self) -> io::Result<()> {
        let arena = &self.arena;
        self.entries
            .sort_unstable_by(|a, b| a.text(arena).cmp(b.text(arena)));
        for group in self
            .entries
            .chunk_by(|a, b| a.text(arena)[0] == b.text(arena)[0])
        {
            let first = group[0].text(arena);
            let kind =
                lazy_dictionary::text_kind(first).ok_or_else(|| bad("invalid source term"))?;
            let slot = KINDS
                .iter()
                .position(|&tag| tag == kind)
                .ok_or_else(|| bad("unsupported source term"))?;
            let start = self.tape.bytes;
            let mut previous = &[][..];
            let mut distinct = 0;
            let mut longest = 0;
            for entry in group {
                let text = entry.text(arena);
                distinct += u64::from(text != previous);
                longest = longest.max(text.len());
                if page::push(&mut self.page, entry.code, previous, text) {
                    self.tape.flush(&mut self.page)?;
                }
                previous = text;
            }
            self.tape.flush(&mut self.page)?;
            self.tape.by_kind[slot].push(Run {
                first: bound(first, false),
                last: bound(previous, true),
                bytes: start..self.tape.bytes,
                rows: group.len(),
                distinct,
                longest,
            });
        }
        self.arena.clear();
        self.entries.clear();
        Ok(())
    }

    pub(super) fn finish(mut self) -> io::Result<Runs> {
        self.spill()?;
        Ok(self.tape)
    }
}

fn chains(runs: &[Run]) -> Vec<Vec<&Run>> {
    ranges::chains(runs, |r| (&r.first, &r.last))
}

fn longest(chain: &[&Run]) -> usize {
    chain.iter().map(|r| r.longest).max().unwrap_or(0)
}

impl Runs {
    fn check_len(&self) -> io::Result<()> {
        if self.file.metadata()?.len() != self.bytes {
            return Err(bad("source term tape length mismatch"));
        }
        Ok(())
    }

    fn flush(&mut self, page: &mut Vec<u8>) -> io::Result<()> {
        let bytes = page::flush(page, &mut self.file)?;
        self.bytes = self
            .bytes
            .checked_add(bytes)
            .ok_or_else(|| bad("source term tape overflow"))?;
        Ok(())
    }

    pub(super) fn fits(&self, budget: usize) -> bool {
        let mut max_bytes = 0;
        let mut max_chains = 0;
        for runs in &self.by_kind {
            let streams = chains(runs);
            let bytes = streams.iter().fold(0usize, |sum, chain| {
                let n = longest(chain);
                sum.saturating_add(page::capacity(n) + n + 512)
            });
            max_bytes = max_bytes.max(bytes);
            max_chains = max_chains.max(streams.len());
        }
        let ok = max_bytes <= budget && max_chains <= 512;
        if std::env::var_os("TL_BUILD_TRACE").is_some() {
            eprintln!(
                "[build terms] bytes={} runs={} max_chains={max_chains} merge_bytes={max_bytes} fallback={}",
                self.bytes,
                self.by_kind.iter().map(Vec::len).sum::<usize>(),
                !ok
            );
        }
        ok
    }

    /// A late recursive term or excessive overlap can still use the
    /// ordinary sorter without asking the source iterator to rewind.
    pub(super) fn replay(
        self,
        mut push: impl FnMut(u32, &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        self.check_len()?;
        let mut text = Vec::new();
        for runs in &self.by_kind {
            let mut cursor = Cursor::new(&self.file, runs.iter().collect());
            while let Some(code) = cursor.advance(&mut text)? {
                push(code, &text)?;
            }
        }
        self.discard()
    }

    fn literals(&self) -> io::Result<u64> {
        let streams = chains(&self.by_kind[2]);
        if let [chain] = streams.as_slice()
            && chain.array_windows().all(|[a, b]| a.last < b.first)
        {
            return Ok(chain.iter().map(|r| r.distinct).sum());
        }
        let mut merge = Merge::new(&self.file, streams)?;
        let mut text = Vec::new();
        let mut n = 0;
        while merge.distinct(&mut text, |_| Ok(()))? {
            n += 1;
        }
        Ok(n)
    }

    pub(super) fn write(
        self,
        scratch: &Path,
        map: &mut Translation,
    ) -> io::Result<(u64, ([u8; 32], bool))> {
        self.check_len()?;
        let literals = self.literals()?;
        let mut slot = 0;
        let mut rank = literals;
        let mut unique = 0;
        let mut active = None;
        let identity = lazy_dictionary::write_coded_terms(scratch, |text| {
            while slot < KINDS.len() {
                if active.is_none() {
                    active = Some(Merge::new(&self.file, chains(&self.by_kind[slot]))?);
                }
                let id = TermId((KINDS[slot] << 60) | rank);
                if active
                    .as_mut()
                    .unwrap()
                    .distinct(text, |code| map.assign(u64::from(code), id))?
                {
                    unique += 1;
                    rank += 1;
                    return Ok(Some(id));
                }
                active = None;
                slot += 1;
                if slot == 2 {
                    rank = 0;
                }
            }
            Ok(None)
        })?;
        if rank != literals {
            return Err(bad("inconsistent literal term count"));
        }
        drop(active);
        self.discard()?;
        Ok((unique, identity))
    }

    fn discard(self) -> io::Result<()> {
        drop(self.file);
        fs::remove_file(self.path)
    }
}

struct Cursor<'a> {
    file: &'a File,
    pending: std::vec::IntoIter<&'a Run>,
    input: Option<ranges::Extent<'a>>,
    left: usize,
    longest: usize,
    page: Vec<u8>,
    pos: usize,
}

impl<'a> Cursor<'a> {
    fn new(file: &'a File, chain: Vec<&'a Run>) -> Self {
        let longest = longest(&chain);
        Self {
            file,
            pending: chain.into_iter(),
            input: None,
            left: 0,
            longest,
            page: Vec::with_capacity(page::capacity(longest)),
            pos: 0,
        }
    }

    fn advance(&mut self, text: &mut Vec<u8>) -> io::Result<Option<u32>> {
        if self.left == 0 {
            let Some(run) = self.pending.next() else {
                return Ok(None);
            };
            self.left = run.rows;
            self.input = Some(ranges::Extent::new(self.file, run.bytes.clone()));
            text.clear();
        }
        let input = self.input.as_mut().unwrap();
        if self.pos == self.page.len() {
            page::load(input, &mut self.page, self.longest)?;
            self.pos = 0;
        }
        let mut rest = &self.page[self.pos..];
        let code = page::next(&mut rest, text, self.pos == 0, self.longest)?;
        self.pos = self.page.len() - rest.len();
        self.left -= 1;
        if self.left == 0 && (!rest.is_empty() || input.read(&mut [0; 1])? != 0) {
            return Err(bad("unexpected trailing source terms"));
        }
        Ok(Some(code))
    }
}

struct Merge<'a> {
    cursors: Vec<Cursor<'a>>,
    heap: BinaryHeap<Reverse<(Vec<u8>, usize, u32)>>,
}

impl<'a> Merge<'a> {
    fn new(file: &'a File, streams: Vec<Vec<&'a Run>>) -> io::Result<Self> {
        let mut cursors = Vec::with_capacity(streams.len());
        let mut heap = BinaryHeap::with_capacity(streams.len());
        for (i, chain) in streams.into_iter().enumerate() {
            let mut cursor = Cursor::new(file, chain);
            let mut text = Vec::with_capacity(cursor.longest);
            let code = cursor
                .advance(&mut text)?
                .ok_or_else(|| bad("empty source term run"))?;
            heap.push(Reverse((text, i, code)));
            cursors.push(cursor);
        }
        Ok(Self { cursors, heap })
    }

    fn distinct(
        &mut self,
        out: &mut Vec<u8>,
        mut assign: impl FnMut(u32) -> io::Result<()>,
    ) -> io::Result<bool> {
        let Some(Reverse((first, _, _))) = self.heap.peek() else {
            return Ok(false);
        };
        out.clear();
        out.extend_from_slice(first);
        while let Some(mut top) = self.heap.peek_mut() {
            if top.0.0 != *out {
                break;
            }
            let Reverse((text, i, code)) = &mut *top;
            assign(*code)?;
            match self.cursors[*i].advance(text)? {
                Some(next) => *code = next,
                None => {
                    std::collections::binary_heap::PeekMut::pop(top);
                }
            }
        }
        Ok(true)
    }
}

#[cfg(test)]
mod tests;
