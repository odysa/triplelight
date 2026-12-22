// A second word overlays the 32-bit shift and the adjacent padding.
fn fine(x: u64, low: u64, shift: u32) -> u64 {
    let d = x.saturating_sub(low);
    (d >> shift.saturating_sub(3)) & 7
}
fn residue(keys: &[usize], original: &[u64], table: LaneCodes) -> u64 {
    if keys.is_empty() || keys.len() > 16 {
        return 0;
    }
    let mut bits = u64::from(table.shift) << 48;
    for (i, &rank) in keys.iter().enumerate() {
        bits |= fine(original[rank], table.offset, table.shift) << (i * 3);
    }
    bits
}
fn refined(id: u64, key: u64, rank: usize, table: LaneCodes, bits: u64) -> usize {
    let shift = (bits >> 48) as u32;
    let probe = fine(id, table.offset, shift);
    let mark = (bits >> (rank * 3)) & 7;
    if probe != mark {
        assert_eq!(probe.cmp(&mark), id.cmp(&key));
        1
    } else if shift <= 3 {
        assert_eq!(id, key);
        2
    } else {
        3
    }
}
