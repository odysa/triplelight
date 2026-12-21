//! A range query pays once per tile it touches. Its fixed term is the
//! number of clipped runs. Every internal seam adds its weight once.
use super::chords::Chord;

#[derive(Clone, Copy, Debug)]
pub struct Probe<K, T> {
    pub key: K,
    pub low: T,
    pub high: Option<T>,
    pub weight: u32,
}

#[derive(Clone, Copy, Debug)]
pub enum Workload<'a> {
    Subjects(&'a [Probe<u64, [u64; 2]>]),
    Labels(&'a [Probe<[u64; 2], u64>]),
}

impl Workload<'_> {
    pub(super) fn compile(self, subjects: &[u64], labels: &[[u64; 2]], coefficient: u32) -> Price {
        match self {
            Self::Subjects(queries) => Price::new(queries, subjects, labels, coefficient, false),
            Self::Labels(queries) => Price::new(queries, labels, subjects, coefficient, true),
        }
    }
}

pub(super) struct Price {
    events: Vec<(usize, usize, i128)>,
    ranks: Vec<usize>,
    unit: u128,
    reverse: bool,
}

impl Price {
    fn new<K: Ord, T: Ord>(
        queries: &[Probe<K, T>],
        keys: &[K],
        domain: &[T],
        coefficient: u32,
        reverse: bool,
    ) -> Self {
        let mut events = Vec::new();
        for q in queries {
            let Ok(key) = keys.binary_search(&q.key) else {
                continue;
            };
            let floor = domain.partition_point(|v| *v < q.low);
            let end = q
                .high
                .as_ref()
                .map_or(domain.len(), |high| domain.partition_point(|v| v < high));
            if floor + 1 < end && q.weight > 0 {
                let amount = i128::from(q.weight);
                events.extend([(floor + 1, key, amount), (end, key, -amount)]);
            }
        }
        let mut ranks: Vec<_> = events.iter().map(|event| event.1).collect();
        ranks.sort_unstable();
        ranks.dedup();
        for (_, i, _) in &mut events {
            *i = ranks.binary_search(i).unwrap();
        }
        events.sort_unstable();
        Self {
            events,
            ranks,
            unit: u128::from(coefficient),
            reverse,
        }
    }

    pub fn reversed(&self) -> bool {
        self.reverse
    }

    pub fn coefficient(&self) -> u128 {
        self.unit
    }

    /// Sweep the strict window interiors. A Fenwick tree gives the
    /// active demand over all key ranks incident to the current chord.
    pub fn weights(&self, chords: &[Chord]) -> Vec<u128> {
        let mut tree = vec![0i128; self.ranks.len() + 1];
        let mut stream = self.events.iter().copied().peekable();
        let mut values = Vec::with_capacity(chords.len());
        for &(x, start, end) in chords {
            while let Some((_, rank, delta)) = stream.next_if(|&(at, _, _)| at <= x) {
                let mut i = rank + 1;
                while i < tree.len() {
                    tree[i] += delta;
                    i += i.isolate_lowest_one();
                }
            }
            let sum = |mut i: usize| {
                let mut n = 0;
                while i != 0 {
                    n += tree[i];
                    i &= i - 1;
                }
                n
            };
            let before = |rank| sum(self.ranks.partition_point(|&k| k < rank));
            let cost = before(end) - before(start);
            debug_assert!(cost >= 0);
            values.push(self.unit.saturating_sub(cost as u128));
        }
        values
    }
}
