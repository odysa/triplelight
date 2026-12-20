# Mirrored policy timings for the ten observed WDBench batches

[Timing receipts](../bench/results/crj-corpus/cohorts/summary.json) ·
[Paired analysis](../bench/results/crj-corpus/cohorts/mirrors.json) ·
[Design and drift model](crj-corpus-mirrors.md) ·
[Independent work analysis](crj-corpus-cohorts.md)

Forward-only had the smallest summed successful latency in both interfaces.
Meeting beat frozen main in 36 of 36 embedded pairs and 32 of 36 HTTP
pairs. Four expensive queries accounted for 98.5% of the embedded savings
and 99.1% of the HTTP savings. The ten selected batches are the ones
where the [full observer](crj-corpus.md) saw a CRJ opportunity. They
represent ten of 2,658 queries on this store.

## Coverage and clocks

The timing jobs used the same boot and 1,253,567,798-triple store.
Main is `8627e703`. The other policies share `83c9f768`. The campaign
used four Rayon threads per worker, a 6,144 MiB cache, a 1,024 MiB query
budget and a 12,288 MiB worker cgroup. Diagnostics were off. Each policy
had four starts scheduled in two mirrored blocks. Each start ran the
same ten requests in order without a warmup. The OS page cache persisted.

Each interface returned 288 complete answers across 320 requests.
All 576 complete typed bags matched independent HDT results. All 64
failures occurred on `c2rpqs/143`, whose independent answer contains
709,993 rows. On each interface main and disabled timed out four times
each at the 60 s limit. The six enabled policies exceeded the 100,000-row
limit 24 times in embedded Rust and the 32 MiB limit 24 times in HTTP.
The embedded counts match the reference count. These 48 capped attempts
provide no typed equivalence evidence. No worker had an OOM kill.

Quantiles use nearest rank over the 36 successful observations per row.
The p99 is their maximum. Embedded timing ends after ID visitation,
before typed export. HTTP timing includes the loopback connection and
response body. The typed column totals these successful clocks. Wall
sums the 40 request exchanges, including failures. Peak is the largest
worker cgroup high-water mark observed in each arm. Wins count strictly
faster measured clocks in paired passes against main on the nine common
successes.

| Interface | Arm | p50 / p95 / p99 ms | Typed s | Wall s | Peak MiB | Wins of 36 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Rust | main | 1595.6 / 10902.3 / 11081.3 | 183.703 | 424.564 | 3255 | – |
| Rust | disabled | 1520.5 / 10822.5 / 11076.9 | 182.932 | 423.808 | 3258 | 24 |
| Rust | forward | 818.7 / 1494.4 / 1566.3 | 30.442 | 40.537 | 3260 | 36 |
| Rust | reverse | 1076.4 / 2345.8 / 2504.8 | 40.056 | 55.114 | 3289 | 32 |
| Rust | heuristic | 848.3 / 1523.5 / 1542.1 | 31.416 | 41.823 | 3227 | 36 |
| Rust | independent | 837.1 / 1564.4 / 1578.9 | 31.247 | 56.962 | 3260 | 31 |
| Rust | paired | 837.9 / 1556.6 / 1573.4 | 31.128 | 41.796 | 3252 | 35 |
| Rust | meeting | 850.5 / 1445.7 / 1465.3 | 30.778 | 41.249 | 3253 | 36 |
| HTTP | main | 1738.8 / 10979.5 / 11033.5 | 184.344 | 424.624 | 3250 | – |
| HTTP | disabled | 1735.5 / 10857.9 / 10878.2 | 184.108 | 424.368 | 3264 | 17 |
| HTTP | forward | 893.1 / 1650.5 / 1760.2 | 32.884 | 44.254 | 3295 | 31 |
| HTTP | reverse | 1147.9 / 2409.5 / 2433.0 | 42.908 | 59.226 | 3328 | 27 |
| HTTP | heuristic | 905.3 / 1685.6 / 1717.3 | 33.938 | 45.422 | 3265 | 29 |
| HTTP | independent | 940.5 / 1574.9 / 1615.1 | 33.677 | 60.433 | 3291 | 28 |
| HTTP | paired | 939.7 / 1663.2 / 1688.8 | 33.994 | 45.981 | 3309 | 29 |
| HTTP | meeting | 884.9 / 1656.7 / 1690.2 | 32.942 | 45.091 | 3289 | 32 |

Meeting beat forward on only 13 of 36 embedded pairs and 21 of 36 HTTP
pairs. Summing all matched differences, meeting cost 336.617 ms more in
embedded Rust and 57.788 ms more over HTTP. The HTTP win count and sum
therefore rank these policies differently. The four dominant batches for
the main comparison were `/129`, `/133`, `/125` and `/132`. Their share
uses their summed main-minus-meeting clocks over the same difference
on all nine successes.

## Where the policies lost

The following lists cover every negative ordinary geometric contrast
against main for the enabled arms. The slot ledger retains individual
pass losses even when the overall contrast is favorable.

* In embedded Rust reverse lost on `/234` by a summed 9.176 s. Independent
  lost on that same query by a summed 15.926 ms.
* In HTTP every enabled policy lost on `/124`. Reverse and independent
  also lost on `/234`, by 9.318 s and 20.445 ms respectively. Heuristic
  and paired lost on `/127`. Under the quadratic sensitivity adjustment,
  the heuristic contrast on `/127` changes sign. Against disabled,
  reverse and independent also change sign on `/127`.
* The control comparison between disabled and main itself changes sign
  under the adjustment on `/129` in Rust and on `/126` and `/123` in HTTP.
  The observed design places 28/29 of the adjusted meeting weight on
  the second block. A [more balanced future design](crj-corpus-balance.md)
  could reduce this dependence. Two blocks cannot identify the true
  drift function.

## A worker-generation confound

`/124` returns an empty bag and was always immediately after `/143`.
Both controls retained their HTTP workers through the timeout. Every
enabled HTTP policy restarted after hitting the byte cap. Thus `/124`
occupied slot seven on main and disabled, but slot one in every enabled
HTTP worker serving it. The next three queries also saw different worker
ages. Embedded Rust made no such restart.

Meeting took 103.586, 56.929, 92.748 and 137.955 ms longer than main on
the four HTTP `/124` passes. It saved 210.006 ms in total on the four
embedded passes. Every successful HTTP exchange recorded zero cgroup
read bytes, which leaves CPU and process-local caches unresolved.
Eight of 288 successful embedded exchanges recorded positive reads,
including four on main and none on meeting. Reversing policy launch
order leaves within-process query order fixed. A control matching
worker age and predecessor is needed to separate a cold worker from a
kernel regression.

| Interface | Starts | Total s | Exchange s | Residual s | Attempts/s | Typed/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rust | 32 | 1,300 | 1,125.853 | 174.147 | 0.246154 | 0.221538 |
| HTTP | 56 | 1,447 | 1,149.400 | 297.600 | 0.221147 | 0.199032 |

These rates include all process starts and cleanup. The residual is
whole-job time less the exchange sum. It includes unknown readiness,
checking and supervisor costs. Allowing one second for truncated job
timestamps gives an unclocked budget of at most 175.1475 s in Rust and
298.6002 s in HTTP. The corresponding mean ceilings per worker start
are 5.474 and 5.333 s. Neither bounds the cost of a single restart.
The [elapsed-time sensitivity bound](crj-corpus-mirrors.md) places the
ordinary control-minus-meeting average start difference on HTTP `/124`
between −36.220 s and +113.081 s. A mirrored ordinal schedule alone
cannot rule out time-dependent effects.

## Replay

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_cohort.py" "$b" --verify "$b/cohorts/summary.json"
python3 -B "$c/corpus_mirrors.py" "$b" --verify "$b/cohorts/mirrors.json"
python3 -B "$c/corpus_mirror_balance.py" --verify "$b/cohorts/balance.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
for mode in ids http
do
  python3 -B "$c/corpus_mirrors.py" "$b" --rows "$mode" |
  awk -F '\t' '
    $9 == "ok" && ($2 == "forward" || $2 == "meeting") {
      key = $1 SUBSEP $3 SUBSEP $4
      if ($2 == "forward") f[key] = $11
      else m[key] = $11
    }
    END {
      for (k in m) {
        if (!(k in f)) exit 1
        n++
        wins += m[k] < f[k]
        delta += m[k] - f[k]
      }
      print n, wins, delta / 1000000
    }'
done
```

The printed columns are matched pairs, meeting wins and the summed
meeting-minus-forward difference in milliseconds. Larger-cap diagnostic
jobs remain a separate phase in the ledger. Their answers have no role
in these latency distributions.
