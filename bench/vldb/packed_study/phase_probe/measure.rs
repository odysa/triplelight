// Appended to the existing isolated process allocator.
pub(super) struct Sample {
    pub peak: usize,
    pub requested: usize,
    pub live: usize,
}

pub(super) fn track<T>(f: impl FnOnce() -> T) -> (T, Sample) {
    let base = LIVE.load(Relaxed);
    HIGH.store(base, Relaxed);
    REQUESTED.store(0, Relaxed);
    let value = f();
    let requested = REQUESTED.load(Relaxed);
    let peak = HIGH.load(Relaxed).checked_sub(base).unwrap();
    let live = LIVE.load(Relaxed).checked_sub(base).unwrap();
    (
        value,
        Sample {
            peak,
            requested,
            live,
        },
    )
}
