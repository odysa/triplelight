//! Layout names shared by the standalone executable and comparison driver.
use crate::contract::Triple;
use crate::radical::{Cover, Relation, Routing, Shape, SpanIndex};

enum Layout {
    Rules(Shape),
    Stride(Option<usize>),
    Splice(Option<usize>),
    Tiles(Cover),
}

pub fn parse(name: &str) -> Option<impl FnOnce(&[Triple]) -> Relation> {
    let (name, fold) = if let Some(layout) = name.strip_suffix("-search") {
        (layout, Some(SpanIndex::Search))
    } else if let Some(layout) = name.strip_suffix("-rank") {
        (layout, Some(SpanIndex::Rank))
    } else {
        (name, None)
    };
    let (shape, mode) = name.split_once('-').unwrap_or((name, "mirrored"));
    let layout = match shape {
        "balanced" | "build" => Layout::Rules(Shape::Balanced),
        "local" => Layout::Rules(Shape::Local),
        "flat" => Layout::Rules(Shape::Flat),
        "runs" => Layout::Rules(Shape::Runs),
        "stride" => Layout::Stride(None),
        "splice" => Layout::Splice(None),
        s if s.starts_with("splice:") => {
            Layout::Splice(Some(s.strip_prefix("splice:")?.parse().ok()?))
        }
        s if s.starts_with("stride:") => {
            Layout::Stride(Some(s.strip_prefix("stride:")?.parse().ok()?))
        }
        "classes" => Layout::Tiles(Cover::Classes),
        "vertical" => Layout::Tiles(Cover::Vertical),
        "horizontal" => Layout::Tiles(Cover::Horizontal),
        "best" => Layout::Tiles(Cover::Best),
        "minimum" => Layout::Tiles(Cover::Minimum),
        _ => return None,
    };
    let mode = match mode {
        "mirrored" => Routing::Mirrored,
        "forward" => Routing::Forward,
        "reverse" => Routing::Reverse,
        "grid" => Routing::Grid,
        _ => return None,
    };
    Some(move |rows: &[Triple]| {
        let db = match layout {
            Layout::Rules(shape) => Relation::routed(rows, shape, mode),
            Layout::Stride(force) => Relation::strided(rows, mode, force),
            Layout::Splice(force) => Relation::spliced(rows, mode, force),
            Layout::Tiles(cover) => Relation::rectangles(rows, cover, mode),
        };
        if let Some(method) = fold {
            db.fold_spans(method)
        } else {
            db
        }
    })
}
