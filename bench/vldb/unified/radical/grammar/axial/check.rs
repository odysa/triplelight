//! Local structural verification. Each axial projection must increase
//! strictly in the relevant descriptor order. No permutation is replayed.
use super::{
    invalid,
    word::{capacity, field, low, replace, BYTES, KEY, LOW, PAGE, SHIFT, WIDTH},
};
use std::io;

fn pull(bytes: &mut &[u8], size: usize) -> io::Result<u64> {
    if size > bytes.len() {
        return Err(invalid());
    }
    let (a, b) = bytes.split_at(size);
    *bytes = b;
    Ok(field(a, size))
}

fn decode(
    mode: u8,
    mut input: &[u8],
    rows: &mut [u64],
    starts: &mut [(u16, u16)],
) -> io::Result<usize> {
    let mut done = 0;
    let mut headers = 0;
    while done < rows.len() {
        let origin = done;
        let raw = pull(&mut input, 6)?;
        let first = raw & KEY;
        let kind = (raw >> 46) as usize;
        if mode < 2 && kind > mode as usize {
            return Err(invalid());
        }
        rows[done] = first;
        done += 1;
        if kind != 0 {
            let axis = kind - 1;
            let mut last = low(first, axis);
            let cap = capacity(axis);
            loop {
                let first_field = pull(&mut input, BYTES[axis])?;
                let code = (first_field >> WIDTH[axis]) as usize;
                let n = cap.min(code + 1);
                if done + n > rows.len() {
                    return Err(invalid());
                }
                for i in 0..n {
                    let here = if i == 0 {
                        first_field & LOW[axis]
                    } else {
                        pull(&mut input, BYTES[axis])?
                    };
                    if here > LOW[axis] || here <= last {
                        return Err(invalid());
                    }
                    rows[done] = replace(first, axis, here);
                    done += 1;
                    last = here;
                }
                if code < cap {
                    break;
                }
            }
        }
        if mode >= 2 {
            starts[headers] = (origin as u16, done as u16);
        }
        headers += 1;
    }
    if !input.is_empty() {
        return Err(invalid());
    }
    Ok(headers)
}

fn projection(
    rows: &[u64],
    ranges: &mut [(u16, u16)],
    axis: usize,
    schedule: bool,
) -> io::Result<()> {
    if schedule {
        ranges.sort_unstable_by_key(|&(i, _)| low(rows[i as usize], axis));
    }
    let mut last = [0u64; PAGE * 2];
    let other = !(LOW[axis] << SHIFT[axis]);
    for &(i, j) in ranges.iter() {
        for &value in &rows[i as usize..j as usize] {
            let key = value & other;
            let mut slot =
                (key.wrapping_mul(0x9e3779b97f4a7c15) >> (64 - last.len().ilog2())) as usize;
            while last[slot] != 0 && (last[slot] - 1) & other != key {
                slot = (slot + 1) % last.len();
            }
            // Zero represents unseen. For a fixed pair, numerical order
            // of the whole low word agrees with the varying coordinate.
            if last[slot] > value {
                return Err(invalid());
            }
            last[slot] = value + 1;
        }
    }
    Ok(())
}

pub(super) fn page(bytes: &[u8], count: usize) -> io::Result<(u64, u64)> {
    let Some((&kind, input)) = bytes.split_first() else {
        return Err(invalid());
    };
    if kind > 3 || !(1..=PAGE).contains(&count) {
        return Err(invalid());
    }
    let mut slots = [0; PAGE];
    let mut spans = [(0, 0); PAGE];
    let rows = &mut slots[..count];
    let runs = decode(kind, input, rows, &mut spans)?;
    if kind < 2 {
        if rows.windows(2).any(|w| w[0] >= w[1]) {
            return Err(invalid());
        }
        return Ok((rows[0], rows[rows.len() - 1]));
    }
    for axis in 0..3 {
        projection(rows, &mut spans[..runs], axis, kind == 3)?;
    }
    Ok((*rows.iter().min().unwrap(), *rows.iter().max().unwrap()))
}
