//! Assemble a band carrier from object-major source ranks, with no
//! unpacked target labels, inverse tags or per-object rank dictionary.
mod place;
use super::{choice, inverse, Bands, Ends, Packed, Policy, Writer};
use crate::adaptive::packed::Draft;
use place::Place;

struct Shape {
    first: u64,
    last: u64,
    columns: usize,
    bits: usize,
    tags: usize,
}

impl Shape {
    /// Adjacent ranks in an object run are distinct and ascending.
    /// Their highest differing bit gives the last width at which
    /// they still cross a band boundary.
    fn measure<T: Copy>(
        rows: usize,
        slots: &[T],
        unpack: &impl Fn(T) -> (u64, usize),
        policy: Policy,
    ) -> Self {
        let mut count = [0usize; choice::MAX_BITS + 1];
        let first = unpack(slots[0]).0;
        let mut last = first;
        let mut columns = 0;
        let mut prior = 0;
        for &slot in slots {
            let (id, row) = unpack(slot);
            let top = if columns == 0 || id != last {
                debug_assert!(id >= last);
                columns += 1;
                choice::MAX_BITS
            } else {
                debug_assert!(prior < row);
                ((prior ^ row).ilog2() as usize).min(choice::MAX_BITS)
            };
            count[top] += 1;
            prior = row;
            last = id;
        }
        for b in (0..choice::MAX_BITS).rev() {
            count[b] += count[b + 1];
        }
        let mut max = 0;
        while max < choice::MAX_BITS && (1 << max) < rows {
            max += 1;
        }
        let bits = policy.band_bits.map(usize::from).unwrap_or_else(|| {
            (0..=max)
                .min_by_key(|&b| {
                    choice::price(
                        b,
                        [rows, columns],
                        slots.len(),
                        count[b],
                        policy.strategy.addressed(),
                    )
                })
                .unwrap()
        });
        Self {
            first,
            last,
            columns,
            bits,
            tags: count[bits],
        }
    }
}

impl Bands {
    /// Input order is (object ID, subject rank). The callback accounts
    /// for groups, nonempty segments and object support, respectively.
    pub(in crate::adaptive) fn from_objects<T: Copy>(
        rows: usize,
        slots: &[T],
        unpack: impl Fn(T) -> (u64, usize),
        policy: Policy,
        report: impl FnOnce(usize, usize, usize),
    ) -> (Self, (u64, Packed)) {
        let Shape {
            first,
            last,
            columns,
            bits,
            tags,
        } = Shape::measure(rows, slots, &unpack, policy);
        let groups = rows.div_ceil(1 << bits);
        let n = slots.len();
        report(groups, tags, columns);
        let mut place = Place::new(groups, n, tags);
        let key = |x: T| {
            let (o, r) = unpack(x);
            (o, r >> bits)
        };
        let runs = || slots.chunk_by(|&a, &b| key(a) == key(b));
        for span in runs() {
            place.add(key(span[0]).1, span.len());
        }
        place.begin();

        let mut targets = Draft::blank(tags, (columns - 1) as u64);
        let mut labels = Draft::blank(columns, last - first - (columns - 1) as u64);
        let mut inverse = Draft::blank(columns, (tags - columns) as u64);
        let mut routes =
            inverse::Direct::new(policy.strategy.addressed(), groups, columns, n, tags);
        let mut data = Writer::new(bits, n);
        let mut prior = first;
        let mut col = 0;
        for (i, span) in runs().enumerate() {
            let (id, g) = key(span[0]);
            if i == 0 || id != prior {
                if i != 0 {
                    inverse.put(col, (i - col - 1) as u64);
                    col += 1;
                    prior = id;
                }
                labels.put(col, id - first - col as u64);
            }
            let (range, target) = place.add(g, span.len());
            targets.put(target, col as u64);
            routes.emit(i, g, col, range.clone());
            let end = range.end;
            for (at, &slot) in range.zip(span) {
                data.push(at, unpack(slot).1, at + 1 == end);
            }
        }
        inverse.put(col, (tags - columns) as u64);
        let (occurrences, distinct) = place.finish();
        let result = Self {
            bits,
            occurrences,
            distinct,
            inverse: Ends(inverse.finish()),
            targets: targets.finish(),
            tags: routes.finish(),
            data: data.finish_known(tags),
            guide: None,
        };
        debug_assert_eq!(
            choice::price(bits, [rows, columns], n, tags, policy.strategy.addressed()),
            result.encoded_bytes()
        );
        (result, (first, labels.finish()))
    }
}
