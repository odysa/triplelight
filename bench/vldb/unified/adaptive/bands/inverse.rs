//! For a known target occurrence store its band and low position bits.
//! A sample of the target at each block end disambiguates the missing
//! high bits. The final block of a band needs no sample comparison.
use super::super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Draft, Packed},
};
use crate::contract::Work;
use std::{io, ops::Range};

fn width(v: usize) -> usize {
    usize::BITS as usize - v.leading_zeros() as usize
}

pub(super) fn bytes(k: usize, groups: usize, cols: usize, count: usize, n: usize) -> usize {
    let tags = n * (width(groups - 1) + k);
    let labels = ((count - 1) >> k) * width(cols - 1);
    11 + 8 * (tags.div_ceil(64) + labels.div_ceil(64))
}

pub(super) fn best(groups: usize, cols: usize, count: usize, n: usize) -> usize {
    let limit = width(count - 1);
    (0..=limit)
        .min_by_key(|&k| (bytes(k, groups, cols, count, n), limit - k))
        .unwrap()
}

pub(super) struct Writer {
    k: usize,
    fences: Option<Vec<u64>>,
    tags: Vec<u64>,
}

impl Writer {
    pub(super) fn new(enabled: bool, groups: usize, cols: usize, count: usize, n: usize) -> Self {
        let k = if enabled {
            best(groups, cols, count, n)
        } else {
            0
        };
        Self {
            k,
            fences: enabled.then(|| vec![0; (count - 1) >> k]),
            tags: Vec::with_capacity(n),
        }
    }

    pub(super) fn append(&mut self, g: usize, col: usize, span: Range<usize>) {
        if let Some(fences) = &mut self.fences {
            let end = (span.end >> self.k).min(fences.len());
            fences[span.start >> self.k..end].fill(col as u64);
        }
        let offset = span.start & ((1 << self.k) - 1);
        self.tags.push(((g << self.k) | offset) as u64);
    }

    pub(super) fn finish(self, groups: usize, cols: usize) -> Inverse {
        let cap = (((groups - 1) as u64) << self.k) | ((1u64 << self.k) - 1);
        Inverse {
            k: self.k,
            fences: self
                .fences
                .map(|f| Packed::with_limit(&f, (cols - 1) as u64)),
            tags: Packed::with_limit(&self.tags, cap),
        }
    }
}

/// Tags arrive by object and then band. Each physical boundary
/// belongs to one segment, so its sampled column can be assigned once.
pub(super) struct Direct {
    k: usize,
    labels: Option<(usize, Draft)>,
    tags: Draft,
}

impl Direct {
    pub(super) fn new(enabled: bool, groups: usize, cols: usize, count: usize, n: usize) -> Self {
        let k = if enabled {
            best(groups, cols, count, n)
        } else {
            0
        };
        let limit = (count - 1) >> k;
        let labels = enabled.then(|| (limit, Draft::blank(limit, (cols - 1) as u64)));
        let cap = (((groups - 1) as u64) << k) | ((1u64 << k) - 1);
        Self {
            k,
            labels,
            tags: Draft::blank(n, cap),
        }
    }

    pub(super) fn emit(&mut self, i: usize, g: usize, col: usize, span: Range<usize>) {
        if let Some((limit, labels)) = &mut self.labels {
            for j in span.start >> self.k..(span.end >> self.k).min(*limit) {
                labels.put(j, col as u64);
            }
        }
        self.tags.put(
            i,
            ((g << self.k) | (span.start & ((1 << self.k) - 1))) as u64,
        );
    }

    pub(super) fn finish(self) -> Inverse {
        Inverse {
            k: self.k,
            fences: self.labels.map(|(_, labels)| labels.finish()),
            tags: self.tags.finish(),
        }
    }
}

pub(super) struct Inverse {
    k: usize,
    fences: Option<Packed>,
    tags: Packed,
}

impl Inverse {
    pub(super) fn shift(&self) -> usize {
        self.k
    }

    pub(super) fn tag(&self, i: usize, w: &mut Work) -> usize {
        self.tags.get(i, w) as usize
    }

    pub(super) fn group(&self, tag: usize) -> usize {
        tag >> self.k
    }

    pub(super) fn start(
        &self,
        tag: usize,
        col: usize,
        span: impl FnOnce(&mut Work) -> Range<usize>,
        w: &mut Work,
    ) -> Option<usize> {
        let fences = self.fences.as_ref()?;
        w.read_bytes += 1;
        let range = span(w);
        let lo = range.start >> self.k;
        let last = (range.end - 1) >> self.k;
        let block = lower(lo, last, |t| fences.get(t, w) < col as u64);
        let first = (block << self.k) | (tag & ((1 << self.k) - 1));
        debug_assert!(range.contains(&first));
        Some(first)
    }

    pub(super) fn kind(&self) -> u8 {
        if self.fences.is_some() {
            6
        } else {
            5
        }
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.tags.save(sink, Field::Index)?;
        if let Some(f) = &self.fences {
            sink.put(&[self.k as u8], Field::Frame)?;
            f.save(sink, Field::Index)?;
        }
        Ok(())
    }

    pub(super) fn open(
        src: &mut Input,
        enabled: bool,
        groups: usize,
        cols: usize,
        count: usize,
        n: usize,
    ) -> io::Result<Self> {
        let tags = Packed::open(src)?;
        guard(tags.len() == n)?;
        let mut w = Work::default();
        let (k, fences) = if enabled {
            let k = usize::from(src.u8()?);
            guard(k <= width(count - 1))?;
            let f = Packed::open(src)?;
            guard(f.len() == (count - 1) >> k)?;
            for t in 0..f.len() {
                guard(f.get(t, &mut w) < cols as u64)?;
            }
            (k, Some(f))
        } else {
            (0, None)
        };
        for i in 0..n {
            guard(tags.get(i, &mut w) >> k < groups as u64)?;
        }
        Ok(Self { k, fences, tags })
    }
}

#[test]
fn every_sample_spacing_finds_first_occurrence_across_unaligned_bands() {
    for len in 1..=256 {
        let groups = [3, len, 2 * len + 1, 1, len + 7];
        let mut intervals = Vec::new();
        let mut spans = Vec::new();
        let mut count = 0;
        for (g, &n) in groups.iter().enumerate() {
            let end = count + n;
            spans.push(count..end);
            let mut col = 0;
            while count < end {
                let next = (count + 1 + (col * 17 + g * 7 + len) % 83).min(end);
                intervals.push((g, col, count..next));
                count = next;
                col += 1;
            }
        }
        let n = intervals.len();
        let cols = intervals.iter().map(|x| x.1).max().unwrap() + 1;
        intervals.sort_unstable_by_key(|(g, col, _)| (*col, *g));
        let mut minimum = usize::MAX;
        for k in 0..=width(count - 1) {
            let mut writer = Writer {
                k,
                fences: Some(vec![0; (count - 1) >> k]),
                tags: Vec::new(),
            };
            for &(g, col, ref range) in &intervals {
                writer.append(g, col, range.clone());
            }
            let inverse = writer.finish(groups.len(), cols);
            let mut work = Work::default();
            for (i, &(g, col, ref occurrence)) in intervals.iter().enumerate() {
                let tag = inverse.tag(i, &mut work);
                assert_eq!(inverse.group(tag), g);
                assert_eq!(
                    inverse.start(tag, col, |_| spans[g].clone(), &mut work),
                    Some(occurrence.start)
                );
            }
            let mut sink = Sink::new(None).unwrap();
            inverse.save(&mut sink).unwrap();
            let s = sink.finish().unwrap();
            let actual = (s.framing + s.navigation) as usize - 16;
            assert_eq!(actual, bytes(k, groups.len(), cols, count, n));
            minimum = minimum.min(actual);
        }
        assert_eq!(
            bytes(
                best(groups.len(), cols, count, n),
                groups.len(),
                cols,
                count,
                n
            ),
            minimum
        );
    }
}
