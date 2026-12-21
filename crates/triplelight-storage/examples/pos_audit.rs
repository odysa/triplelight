//! Reconstruct and verify ordered POS on a canonical immutable snapshot.
//! This executable opens files read-only and never constructs a store.
fn main() -> std::io::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let usage = || std::io::Error::other("usage: pos_audit SNAPSHOT_DIR BUDGET_MIB");
    let dir = args.next().ok_or_else(usage)?;
    let bytes = args
        .next()
        .and_then(|s| s.to_str()?.parse::<usize>().ok())
        .and_then(|n| n.checked_mul(1 << 20))
        .filter(|_| args.next().is_none())
        .ok_or_else(usage)?;
    triplelight_storage::disk_index::audit_pos(std::path::Path::new(&dir), bytes)
}
