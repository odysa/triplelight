//! Recover a missing order from one physical sibling sharing the first ID.
//! Hold only the trailing pair of each row of the current prefix. A fixed
//! allocation makes the admission boundary independent of Vec growth rules.
use super::invalid;
use serde_json::json;
use std::io;

type Tail = [u64; 2];

pub(super) struct Groups {
    grant: usize,
    tails: Vec<Tail>,
    last: [u64; 3],
    unordered: bool,
    groups: u64,
    max_group: usize,
    sorts: u64,
    sorted_rows: u64,
}

impl Groups {
    pub(super) fn new(total: u64, grant: usize) -> io::Result<Self> {
        let rows = grant / size_of::<Tail>();
        if rows == 0 {
            return Err(invalid("regroup grant cannot hold a pair"));
        }
        let slots = rows.min(usize::try_from(total).unwrap_or(usize::MAX));
        let mut tails = Vec::new();
        tails
            .try_reserve_exact(slots)
            .map_err(|_| io::Error::other("regroup allocation failed"))?;
        if tails.capacity() > rows {
            return Err(invalid("regroup capacity exceeds grant"));
        }
        Ok(Self {
            grant,
            tails,
            last: [0; 3],
            unordered: false,
            groups: 0,
            max_group: 0,
            sorts: 0,
            sorted_rows: 0,
        })
    }

    pub(super) fn push(
        &mut self,
        key: [u64; 3],
        emit: &mut impl FnMut([u64; 3]) -> io::Result<()>,
    ) -> io::Result<()> {
        if key.contains(&0) || key <= self.last {
            return Err(invalid("expected a strict nonzero sibling order"));
        }
        if key[0] != self.last[0] {
            self.drain(emit)?;
        }
        if self.tails.len() == self.tails.capacity() {
            return Err(invalid("first-key group exceeds reserved pair slots"));
        }
        let pair = [key[2], key[1]];
        self.unordered |= self.tails.last().is_some_and(|prev| *prev > pair);
        self.tails.push(pair);
        self.last = key;
        Ok(())
    }

    fn drain(&mut self, emit: &mut impl FnMut([u64; 3]) -> io::Result<()>) -> io::Result<()> {
        if self.tails.is_empty() {
            return Ok(());
        }
        self.groups += 1;
        self.max_group = self.max_group.max(self.tails.len());
        if self.unordered {
            self.tails.sort_unstable();
            self.sorts += 1;
            self.sorted_rows += self.tails.len() as u64;
        }
        for &[x, y] in &self.tails {
            emit([self.last[0], x, y])?;
        }
        self.tails.clear();
        self.unordered = false;
        Ok(())
    }

    pub(super) fn finish(
        mut self,
        emit: &mut impl FnMut([u64; 3]) -> io::Result<()>,
    ) -> io::Result<serde_json::Value> {
        self.drain(emit)?;
        Ok(json!({
            "grant_bytes":self.grant, "pair_bytes":size_of::<Tail>(),
            "reserved_bytes":self.tails.capacity() * size_of::<Tail>(),
            "peak_pairs":self.max_group, "groups":self.groups,
            "sorted_groups":self.sorts, "sorted_rows":self.sorted_rows,
            "scratch_file_bytes":0,
        }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn transpose(
        input: &[[u64; 3]],
        grant: usize,
    ) -> io::Result<(Vec<[u64; 3]>, serde_json::Value)> {
        let mut groups = Groups::new(input.len() as u64, grant)?;
        let mut output = Vec::new();
        let mut emit = |key| {
            output.push(key);
            Ok(())
        };
        for &key in input {
            groups.push(key, &mut emit)?;
        }
        let bill = groups.finish(&mut emit)?;
        Ok((output, bill))
    }

    #[test]
    fn all_subsets_sort_only_the_disordered_groups() {
        let input = [1, u64::MAX]
            .into_iter()
            .flat_map(|s| {
                [2, 3]
                    .into_iter()
                    .flat_map(move |p| [4, 5, u64::MAX].into_iter().map(move |o| [s, p, o]))
            })
            .collect::<Vec<_>>();
        for mask in 0..(1u32 << input.len()) {
            let mut want = Vec::new();
            let mut rows = Vec::new();
            for (i, &[s, p, o]) in input.iter().enumerate() {
                if mask >> i & 1 != 0 {
                    rows.push([s, p, o]);
                    want.push([s, o, p]);
                }
            }
            let (got, bill) = transpose(&rows, 6 * 16).unwrap();
            let groups = want.chunk_by(|a, b| a[0] == b[0]);
            let (mut count, mut largest, mut sorts, mut changed) = (0, 0, 0, 0);
            for group in groups {
                count += 1;
                largest = largest.max(group.len());
                if !group.is_sorted() {
                    sorts += 1;
                    changed += group.len();
                }
            }
            want.sort();
            assert_eq!(got, want);
            assert_eq!(bill["groups"], count);
            assert_eq!(bill["peak_pairs"], largest);
            assert_eq!(bill["sorted_groups"], sorts);
            assert_eq!(bill["sorted_rows"], changed);
            assert_eq!(bill["reserved_bytes"], rows.len().min(6) * 16);
        }
    }

    #[test]
    fn grants_are_per_group_and_rejection_is_terminal() {
        let rows = [[1, 2, 3], [1, 3, 2], [4, 3, 2], [4, 4, 1]];
        assert!(transpose(&rows, 32).is_ok());
        assert!(transpose(&rows, 31).is_err());
        assert!(transpose(&rows, 15).is_err());
        for broken in [
            [rows[2], rows[0]],
            [rows[1], rows[0]],
            [rows[2]; 2],
            [rows[2], [4, 5, 0]],
        ] {
            assert!(transpose(&broken, 64).is_err());
        }
        let mut groups = Groups::new(2, 32).unwrap();
        let mut broken = |_| Err(io::Error::from(io::ErrorKind::BrokenPipe));
        groups.push(rows[0], &mut broken).unwrap();
        assert_eq!(
            groups.finish(&mut broken).unwrap_err().kind(),
            io::ErrorKind::BrokenPipe
        );
    }
}
