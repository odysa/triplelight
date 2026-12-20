//! DISTINCT over the leading column of a sorted two-key index tail.
use crate::model::TermId;

pub(crate) fn count(mut rows: &[[TermId; 2]]) -> u64 {
    // An equal endpoint proves the entire prefix has a single key.
    // Cap binary searches so mixed distributions stay cheap to scan.
    let mut skipped = 0;
    while rows.len() >= 1024 && skipped < 64 && rows[0][0] == rows[1023][0] {
        let end = rows.partition_point(|pair| pair[0] == rows[0][0]);
        rows = &rows[end..];
        skipped += 1;
    }

    // Every change between adjacent rows starts one more distinct value.
    skipped
        + u64::from(!rows.is_empty())
        + rows
            .windows(2)
            .map(|w| u64::from(w[0][0] != w[1][0]))
            .sum::<u64>()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sorted_tails_match_deduplicated_keys() {
        for widths in [
            vec![],
            vec![1],
            vec![1023, 1, 1024],
            vec![1024, 1025, 1, 4, 4096],
            vec![1024; 64],
            vec![1025; 67],
            vec![1; 65537],
        ] {
            let mut rows = Vec::new();
            for (i, width) in widths.iter().enumerate() {
                let key = TermId(((i as u64) << 38) + 1);
                rows.extend((1..=*width).map(|j| [key, TermId(j)]));
            }
            assert_eq!(count(&rows), widths.len() as u64);
        }
    }
}
