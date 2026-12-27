// Python-generated prefix oracle at Q = 2^16, two roots and two keys per role.
use super::*;

#[test]
fn every_two_root_two_key_prefix() {
    let mut tape = Vec::new();
    let mut depth_counts = [0; 7];
    for line in include_str!("compact.txt").lines() {
        let fields: Vec<u64> = line
            .split_ascii_whitespace()
            .map(|s| s.parse().unwrap())
            .collect();
        let [depth, input, flags, reuse, ticks, steps, active]: [u64; 7] =
            fields.try_into().unwrap();
        tape.truncate(depth as usize - 1);
        tape.push((input, flags, reuse, ticks, steps, active));
        assert_eq!(tape.len(), depth as usize);
        depth_counts[tape.len()] += 1;
        let mut space = Space::new(None, 0, None).unwrap();
        let mut batch = Batch::new((2, 2), &mut space).unwrap();
        let mut cells = 0u8;
        let mut work = [0u64; 3];
        let (mut ties, mut free) = (0, 0);
        for &(word, delivered, reused, time, count, activations) in &tape {
            let roots = ((word & 1) as u32, ((word >> 1) & 1) as u32);
            let ids = [(word >> 2) & 1, (word >> 3) & 1];
            let keys = ids.map(|v| (TermId(1 + v), UNBOUND));
            let moves = batch.bid(roots, keys, &mut space).unwrap();
            for (side, action) in moves.into_iter().enumerate() {
                let position = 2 * side + ids[side] as usize;
                cells |= 1 << position;
                let buy = delivered & (1 << side) != 0;
                let old = reused & (1 << side) != 0;
                let value = (position != 0).then_some(TermId(100 + position as u64));
                let mut called = false;
                let reply = action.take(|| {
                    called = true;
                    value
                });
                assert_eq!(reply, buy.then_some((value, old)));
                assert_eq!(called, buy && !old);
            }
            work[0] += activations;
            work[1] += count;
            work[2] += time;
            ties += u64::from(delivered == 3);
            free += u64::from(time == 0);
        }
        let ([both, zero, exposed, _], actual) = batch.close(&mut space).unwrap();
        assert_eq!(
            [both, zero, exposed],
            [ties, free, u64::from(cells.count_ones())]
        );
        assert_eq!(actual, work);
    }
    assert_eq!(depth_counts, [0, 1, 9, 40, 102, 158, 110]);
}
