//! Derive both block streams and their local matching in linear work.
//! No n-element permutation or triple sort is needed. The only additional
//! per-edge staging beyond the two projections is one within-block offset.
use super::super::{offsets, reverse, width, Code};
use super::{wires, Bands, Bits, Paired, MAX_SHIFT};

/// In MSD matrix terminal order, labels appear in bit-reversed order.
/// Missing labels consume no slots, including in a partial final block.
fn terminal_order(blocks: usize) -> impl Iterator<Item = usize> {
    let bits = width(blocks);
    (0..1 << bits)
        .map(move |i| if bits == 0 { 0 } else { reverse(i, bits) })
        .filter(move |&v| v < blocks)
}

fn matching<C: Code>(labels: &[C], offsets: &[u16], k: usize) -> wires::Wires {
    let n = labels.len();
    let blocks = n.div_ceil(k);
    let mut counts = vec![0u16; blocks];
    let mut ranks = vec![0u16; k];
    let mut permutation = Vec::with_capacity(k);
    let mut result = wires::Builder::new(n);
    let mut base = 0;
    for block in terminal_order(blocks) {
        // In the object block, rank each edge among preceding occurrences
        // from the same PS block. At most k positions enter one tile.
        let start = block * k;
        let group = &labels[start..(start + k).min(n)];
        for (j, &a) in group.iter().enumerate() {
            ranks[j] = counts[a.value()];
            counts[a.value()] += 1;
        }
        // Within a fixed object block, stable PS order puts each tile
        // in a contiguous run. Scatter its matching in PS terminal order.
        let mut i = base;
        while i < base + group.len() {
            let id = group[usize::from(offsets[i])].value();
            let end = i + usize::from(counts[id]);
            permutation.clear();
            permutation.extend(offsets[i..end].iter().map(|&v| ranks[usize::from(v)]));
            result.tile(i, &permutation);
            counts[id] = 0;
            i = end;
        }
        base += group.len();
    }
    result.finish(n)
}

impl Bands {
    pub(in super::super::super) fn pair<C: Code>(
        mut input: Vec<C>,
        positions: Vec<usize>,
        sigma: usize,
        shift: usize,
    ) -> Self {
        let n = input.len();
        assert!(n > 0 && (1..=MAX_SHIFT).contains(&shift));
        let k = 1 << shift;
        let starts = Bits::starts(n, positions.into_iter());
        let blocks = n.div_ceil(k);
        let mut freq = vec![0; sigma];
        for &o in &input {
            freq[o.value()] += 1;
        }
        let mut next = offsets(freq);
        let objects = Bits::starts(n, next.iter().copied());
        let mut cursor = vec![0; blocks];
        let mut base = 0;
        for b in terminal_order(blocks) {
            cursor[b] = base;
            base += k.min(n - b * k);
        }
        let mut labels = vec![C::default(); n];
        let mut low = vec![0u16; n];
        for (i, item) in input.iter_mut().enumerate() {
            let j = &mut next[item.value()];
            let block = *j >> shift;
            labels[*j] = C::ordinal(i >> shift);
            low[cursor[block]] = (*j % k) as u16;
            cursor[block] += 1;
            *j += 1;
            *item = C::ordinal(block);
        }
        drop(next);
        drop(cursor);
        let wires = matching(&labels, &low, k);
        drop(low);
        let paired = Paired {
            objects,
            columns: C::finish(labels, blocks, false),
            wires,
            shift,
        };
        Self::mirrored(starts, C::finish(input, blocks, false), paired)
    }
}
