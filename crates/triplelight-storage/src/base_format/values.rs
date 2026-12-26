//! The build choice never controls how an existing snapshot is decoded.
use crate::model::{TermId, id_tag};

pub(crate) fn enabled() -> bool {
    #[cfg(test)]
    if let Some(enabled) = TEST_MODE.get() {
        return enabled;
    }
    std::env::var_os("TL_VALUE_IDS").is_some_and(|v| v == "1" || v == "source")
}

// POS rows are ordered by object. Visit each tag run once regardless of its size.
pub(crate) fn mask<R>(mut rows: &[R], object: impl Fn(&R) -> TermId) -> u16 {
    let mut mask = 0;
    while let Some(first) = rows.first() {
        let tag = id_tag::of(object(first));
        mask |= 1 << tag;
        rows = &rows[rows.partition_point(|r| id_tag::of(object(r)) == tag)..];
    }
    mask
}

#[cfg(test)]
thread_local! {
    static TEST_MODE: std::cell::Cell<Option<bool>> = const { std::cell::Cell::new(None) };
}

#[cfg(test)]
pub(crate) fn with<T>(enabled: bool, f: impl FnOnce() -> T) -> T {
    struct Reset(Option<bool>);
    impl Drop for Reset {
        fn drop(&mut self) {
            TEST_MODE.set(self.0);
        }
    }
    let _reset = Reset(TEST_MODE.replace(Some(enabled)));
    f()
}
