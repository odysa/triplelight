//! A physical recipe changes construction or one kernel. The query program,
//! timer and serialized result checks remain identical to the controls.
use super::adaptive::{self, Policy, Strategy};
use super::anchor_scan::Anchors;
use super::axial::{Policy as Axis, Relation as Axial};
use super::radical::{self, Cover, Routing, Shape};
use super::reverse_lists::{Accelerated, Single, Tiered, NIBBLE, PACKED, STRIDE, WIDE};
use super::{invalid, operations, permutations::Copies, run, succinct, trace};
use crate::contract::{Index, Triple};
use std::io;

fn tiles(rows: &[Triple], strategy: Strategy) -> adaptive::Relation {
    let plan = Policy {
        strategy,
        ..Policy::default()
    };
    adaptive::Relation::with_policy(rows, plan, |_, _, _| 1)
}

fn grammar(rows: &[Triple], shape: Shape, routing: Routing) -> radical::Relation {
    radical::Relation::routed(rows, shape, routing)
}

pub(super) fn launch(name: &str, args: &[String]) -> io::Result<()> {
    use radical::Relation as Stars;
    #[cfg(feature = "fiber")]
    use succinct::hybrid::Fibers;
    use Routing::{Forward, Mirrored, Reverse};
    use Shape::{Flat, Runs};
    macro_rules! generic {
        ($build:expr) => {
            run(args, None, trace, $build, operations::aggregate)
        };
    }
    match name {
        "D" => generic!(succinct::Relation::build),
        "D-tier" => run(
            args,
            None,
            Tiered::<false>::trace,
            Tiered::<false>::build,
            operations::aggregate,
        ),
        "D-tier-meet" => run(
            args,
            None,
            Tiered::<true>::trace,
            Tiered::<true>::build,
            operations::aggregate,
        ),
        "D-single" => run(
            args,
            None,
            Single::trace,
            Single::build,
            operations::aggregate,
        ),
        "D-lists" => run(
            args,
            None,
            Accelerated::<PACKED>::trace,
            Accelerated::<PACKED>::build,
            operations::aggregate,
        ),
        "D-nibble" => run(
            args,
            None,
            Accelerated::<NIBBLE>::trace,
            Accelerated::<NIBBLE>::build,
            operations::aggregate,
        ),
        "D-lists-wide" => run(
            args,
            None,
            Accelerated::<WIDE>::trace,
            Accelerated::<WIDE>::build,
            operations::aggregate,
        ),
        "D-lists-stride" => run(
            args,
            None,
            Accelerated::<STRIDE>::trace,
            Accelerated::<STRIDE>::build,
            operations::aggregate,
        ),
        #[cfg(feature = "fiber")]
        "G-role" => generic!(Fibers::<false>::build),
        #[cfg(feature = "fiber")]
        "G-joint" => generic!(Fibers::<true>::build),
        #[cfg(feature = "fiber")]
        "G-role-fold" => run(
            args,
            None,
            trace,
            Fibers::<false>::build,
            Fibers::<false>::aggregate,
        ),
        #[cfg(feature = "fiber")]
        "G-joint-fold" => run(
            args,
            None,
            trace,
            Fibers::<true>::build,
            Fibers::<true>::aggregate,
        ),
        "E-current" => run(
            args,
            None,
            Anchors::<false, false>::trace,
            Anchors::<false, false>::build,
            Anchors::<false, false>::aggregate,
        ),
        "E-combined" => run(
            args,
            None,
            Anchors::<true, true>::trace,
            Anchors::<true, true>::build,
            Anchors::<true, true>::aggregate,
        ),
        "F-axial" => generic!(Axial::build),
        "F-axial-single" => generic!(|rows| Axial::construct(rows, Axis::Single).0),
        "F-axial-posting" => generic!(|rows| Axial::construct(rows, Axis::Posting).0),
        "E" => generic!(adaptive::Relation::build),
        "E-anchors" => generic!(|rows| tiles(rows, Strategy::Anchors)),
        "E-anchors-fold" => run(
            args,
            None,
            trace,
            |rows| tiles(rows, Strategy::Anchors),
            adaptive::Relation::aggregate,
        ),
        "E-pruned" => generic!(|rows| tiles(rows, Strategy::Pruned)),
        "F" => generic!(Stars::build),
        "F-flat" => generic!(|rows| grammar(rows, Flat, Mirrored)),
        "F-runs" => generic!(|rows| grammar(rows, Runs, Mirrored)),
        "F-runs-forward" => generic!(|rows| grammar(rows, Runs, Forward)),
        "F-runs-reverse" => generic!(|rows| grammar(rows, Runs, Reverse)),
        "F-vertical" => generic!(|rows| Stars::rectangles(rows, Cover::Vertical, Reverse)),
        "F-horizontal" => generic!(|rows| Stars::rectangles(rows, Cover::Horizontal, Reverse)),
        "F-minimum" => generic!(|rows| Stars::rectangles(rows, Cover::Minimum, Reverse)),
        "one" => generic!(Copies::<1>::build),
        "cyclic" => generic!(Copies::<3>::build),
        "six" => generic!(Copies::<6>::build),
        _ => Err(invalid("unknown relation arm")),
    }
}
