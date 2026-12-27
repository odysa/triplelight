# TripleLight documentation

Edit `content.py` for the pages and `assets/` for the shared layout and browser behavior. Build with Python 3 using its standard library.

```sh
python3 -B build.py
python3 -m http.server --bind 127.0.0.1 --directory dist 8080
```

The build copies the [WDBench](../../bench/results/wd-directions-01/contrast.svg),
[grouped count](../../bench/vldb/sp2/ordered/comparison.svg) and BSBM Explore
[owned Rust](../../bench/results/bsbm-peer-01/figures/explore-owned.svg) and
[HTTP](../../bench/results/bsbm-peer-01/figures/explore-http.svg) figures directly
from their replay packages. Include those files in a sparse checkout. Regenerate
each figure in its source package to keep the web and repository versions together.
The Explore evidence has its own source pin, `EXPLORE_REVISION` in `content.py`.

Open `http://127.0.0.1:8080/`. The generated directory also works on static hosts without a router or server-side runtime. The source snapshot is pinned in `content.py`. Review CLI options, client examples and feature descriptions when advancing that pin.

The navigation follows the separation between installation, guides and reference in [DuckDB's docs](https://duckdb.org/docs/stable/), with a small first-graph example inspired by [Ladybug's quickstart](https://docs.ladybugdb.com/get-started/).

## GitHub Pages

The **Documentation site** workflow builds this directory on pull requests and
publishes the static output from `main`. In repository **Settings → Pages**,
choose **GitHub Actions** as the source. After that, a push to `main` that changes
the site or its workflow publishes an update. The workflow also supports manual
runs on `main`.
