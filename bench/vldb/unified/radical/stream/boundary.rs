//! A provisional head shares an expiry within its block. Some labels
//! may continue. Put those before the unchanged labels without assigning
//! a fresh lookup table to every token in the head.
use super::super::{packed::Column, spans::Spans};
use std::cmp::Reverse;
use std::ops::Range;

struct Head {
    span: Range<usize>,
    first: usize,
}

#[derive(Default)]
pub(super) struct Registry {
    heads: Vec<Head>,
    extensions: Vec<(usize, usize)>,
}

struct Move {
    old: usize,
    new: usize,
    first: usize,
    pending: usize,
}

pub(super) struct Positions(Vec<Move>);

impl Positions {
    pub fn translate(&self, pos: usize) -> usize {
        let i = self.0.partition_point(|m| m.old < pos);
        match self.0.get(i) {
            Some(m) if m.old == pos => m.new,
            Some(m) if m.first <= pos => pos + m.pending,
            _ => pos,
        }
    }
    pub fn len(&self) -> usize {
        self.0.len()
    }
}

pub(super) struct Finished {
    pub ranges: Spans,
    pub offsets: Column,
    pub positions: Positions,
}

impl Registry {
    pub fn head(&mut self, span: Range<usize>, first: usize) {
        self.heads.push(Head { span, first });
    }

    pub fn extend(&mut self, slot: usize, end: usize) {
        self.extensions.push((slot, end));
    }

    pub fn finish(self, tokens: usize) -> Finished {
        let Self {
            heads,
            mut extensions,
        } = self;
        extensions.sort_unstable_by_key(|&(i, end)| (i, Reverse(end)));
        extensions.dedup_by_key(|e| e.0);
        let mut moves = Vec::new();
        let mut next = 0;
        let mut starts = Vec::with_capacity(heads.len());
        let mut lengths = Vec::with_capacity(heads.len());
        let mut offsets = Vec::with_capacity(heads.len() + 1);
        let mut position = 0;
        for (i, item) in heads.iter().enumerate() {
            let limit = heads.get(i + 1).map_or(tokens, |next| next.first);
            let first = next;
            while next < extensions.len() && extensions[next].0 < limit {
                next += 1;
            }
            let changed = &mut extensions[first..next];
            let mut add = |end: usize, count: usize| {
                starts.push(item.span.start as u64);
                lengths.push((end - item.span.start) as u64);
                offsets.push(position as u64);
                position += count;
            };
            if !changed.is_empty() {
                changed.sort_unstable_by_key(|&(slot, end)| (Reverse(end), slot));
                let start = moves.len();
                for (j, &(old, _)) in changed.iter().enumerate() {
                    moves.push(Move {
                        old,
                        new: item.first + j,
                        first: item.first,
                        pending: 0,
                    });
                }
                moves[start..].sort_unstable_by_key(|m| m.old);
                for (j, m) in moves[start..].iter_mut().enumerate() {
                    m.pending = changed.len() - j;
                }
                for group in changed.chunk_by(|a, b| a.1 == b.1) {
                    add(group[0].1, group.len());
                }
            }
            let rest = limit - item.first - changed.len();
            if rest > 0 {
                add(item.span.end, rest);
            }
        }
        assert_eq!(position, tokens);
        offsets.push(tokens as u64);
        drop((heads, extensions));
        Finished {
            ranges: Spans::build(&starts, &lengths),
            offsets: Column::increasing(&offsets),
            positions: Positions(moves),
        }
    }
}
