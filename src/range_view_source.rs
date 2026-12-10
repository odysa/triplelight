//! The stored side of a range-count view (views v2, #192), as the executor's `RangeCountView` reads it. Storage and
//! the executor do not depend on each other, so the two meet here.

use std::sync::Arc;

use crate::exec::RangeCountView;
use crate::model::TermId;
use crate::store::range_views::LoadedRangeView;

/// A loaded range view (`Store::load_range_view`, which has already refused a stale one) for the operator to read.
pub struct StoredRangeView(pub Arc<LoadedRangeView>);

impl RangeCountView for StoredRangeView {
    fn range_between(&self, lo: TermId, hi: TermId, row: &mut dyn FnMut(TermId, TermId, u64)) -> std::io::Result<()> {
        self.0.view.for_each_between(lo, hi, row)
    }
}
