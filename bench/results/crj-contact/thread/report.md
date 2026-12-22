# Reusing detached words for ordered deadlines

Native revision `f46d1be60081669f23b837a1d567f1ce2498fdf3`.

| Archive | SHA-256 |
| --- | --- |
| units.json.gz | 5bd38a5f4a51a026c904bc01302c47a807aa05130ea4640832a5b25eaa9d3120 |
| weighted.json.gz | c243a3566c8349a08c7622e4311c867aff8a9e91f59609246efe549ba8802a07 |
| classes.json.gz | 0d7b47d000e55d388afdb896bcdff5df6ea151619d3dbad367eea19222ef56c7 |
| degree-64.json.gz | dd83f93c435965f3e7eae433b38418640d08457700c162105e9909cd45141169 |
| degree-128.json.gz | ca0b9ebc6f675178bf522faf1d986f0f269615c9cadae244f8d82dbc317f3f38 |

## Synthetic and weighted controls

Verified 532 completed runs and 80 interrupted prefixes.
Tiny and Shared count the original and multiple-group weighted query cases.

| Policy | Tiny | Shared |
| --- | --- | --- |
| contact-mixed | 28 | 4 |
| contact-park | 28 | 4 |
| contact-thread | 28 | 4 |

Full controls below use the ordinary hash directory. Peak refers to charged bytes,
Jobs counts scheduled columns, Concurrent is the highest outstanding count and
Extra is the additional scheduler payload. Lists, Passes and Moves describe only
the intrusive ordering work, including extraction of lists already in order.

| Shape | n | Sweep | Plan | Events | Visits | Peak | Jobs | Concurrent | Extra | Lists | Passes | Moves |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| missing | 7 | row | mixed | 46 | 43 | 6392 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 7 | row | park | 46 | 8 | 6504 | 7 | 7 | 112 | 0 | 0 | 0 |
| missing | 7 | row | thread | 46 | 8 | 6392 | 7 | 7 | 0 | 1 | 0 | 0 |
| missing | 7 | column | mixed | 46 | 43 | 6224 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 7 | column | park | 46 | 43 | 6336 | 0 | 0 | 112 | 0 | 0 | 0 |
| missing | 7 | column | thread | 46 | 43 | 6224 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 7 | row | mixed | 46 | 49 | 6392 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 7 | row | park | 46 | 14 | 6504 | 7 | 7 | 112 | 0 | 0 | 0 |
| deep | 7 | row | thread | 46 | 14 | 6392 | 7 | 7 | 0 | 1 | 0 | 0 |
| deep | 7 | column | mixed | 46 | 49 | 6224 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 7 | column | park | 46 | 49 | 6336 | 0 | 0 | 112 | 0 | 0 | 0 |
| deep | 7 | column | thread | 46 | 49 | 6224 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 7 | row | mixed | 46 | 36 | 6448 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 7 | row | park | 46 | 8 | 6560 | 7 | 7 | 112 | 0 | 0 | 0 |
| alias | 7 | row | thread | 46 | 8 | 6448 | 7 | 7 | 0 | 1 | 0 | 0 |
| alias | 7 | column | mixed | 46 | 36 | 6224 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 7 | column | park | 46 | 36 | 6336 | 2 | 2 | 112 | 0 | 0 | 0 |
| alias | 7 | column | thread | 46 | 36 | 6224 | 2 | 2 | 0 | 2 | 0 | 0 |
| alias-deep | 7 | row | mixed | 46 | 42 | 6448 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 7 | row | park | 46 | 14 | 6560 | 7 | 7 | 112 | 0 | 0 | 0 |
| alias-deep | 7 | row | thread | 46 | 14 | 6448 | 7 | 7 | 0 | 1 | 0 | 0 |
| alias-deep | 7 | column | mixed | 46 | 42 | 6224 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 7 | column | park | 46 | 42 | 6336 | 2 | 2 | 112 | 0 | 0 | 0 |
| alias-deep | 7 | column | thread | 46 | 42 | 6224 | 2 | 2 | 0 | 2 | 0 | 0 |
| missing | 127 | row | mixed | 766 | 16003 | 55352 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 127 | row | park | 766 | 128 | 57384 | 127 | 127 | 2032 | 0 | 0 | 0 |
| missing | 127 | row | thread | 766 | 128 | 55352 | 127 | 127 | 0 | 1 | 0 | 0 |
| missing | 127 | column | mixed | 766 | 16003 | 50384 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 127 | column | park | 766 | 16003 | 52416 | 0 | 0 | 2032 | 0 | 0 | 0 |
| missing | 127 | column | thread | 766 | 16003 | 50384 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 127 | row | mixed | 766 | 16129 | 55352 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 127 | row | park | 766 | 254 | 57384 | 127 | 127 | 2032 | 0 | 0 | 0 |
| deep | 127 | row | thread | 766 | 254 | 55352 | 127 | 127 | 0 | 1 | 0 | 0 |
| deep | 127 | column | mixed | 766 | 16129 | 50384 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 127 | column | park | 766 | 16129 | 52416 | 0 | 0 | 2032 | 0 | 0 | 0 |
| deep | 127 | column | thread | 766 | 16129 | 50384 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 127 | row | mixed | 766 | 15876 | 55408 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 127 | row | park | 766 | 128 | 57440 | 127 | 127 | 2032 | 0 | 0 | 0 |
| alias | 127 | row | thread | 766 | 128 | 55408 | 127 | 127 | 0 | 1 | 0 | 0 |
| alias | 127 | column | mixed | 766 | 15876 | 50384 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 127 | column | park | 766 | 15876 | 52416 | 2 | 2 | 2032 | 0 | 0 | 0 |
| alias | 127 | column | thread | 766 | 15876 | 50384 | 2 | 2 | 0 | 2 | 0 | 0 |
| alias-deep | 127 | row | mixed | 766 | 16002 | 55408 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 127 | row | park | 766 | 254 | 57440 | 127 | 127 | 2032 | 0 | 0 | 0 |
| alias-deep | 127 | row | thread | 766 | 254 | 55408 | 127 | 127 | 0 | 1 | 0 | 0 |
| alias-deep | 127 | column | mixed | 766 | 16002 | 50384 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 127 | column | park | 766 | 16002 | 52416 | 2 | 2 | 2032 | 0 | 0 | 0 |
| alias-deep | 127 | column | thread | 766 | 16002 | 50384 | 2 | 2 | 0 | 2 | 0 | 0 |
| braid | 12 | row | mixed | 128 | 111 | 9944 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 12 | row | park | 128 | 51 | 10136 | 6 | 6 | 192 | 0 | 0 | 0 |
| braid | 12 | row | thread | 128 | 51 | 9944 | 6 | 6 | 0 | 1 | 0 | 0 |
| braid | 12 | column | mixed | 128 | 144 | 8596 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 12 | column | park | 128 | 144 | 8788 | 0 | 0 | 192 | 0 | 0 | 0 |
| braid | 12 | column | thread | 128 | 144 | 8596 | 0 | 0 | 0 | 0 | 0 | 0 |
| weave | 12 | row | mixed | 128 | 81 | 9944 | 0 | 0 | 0 | 0 | 0 | 0 |
| weave | 12 | row | park | 128 | 24 | 10136 | 9 | 7 | 192 | 0 | 0 | 0 |
| weave | 12 | row | thread | 128 | 24 | 9944 | 9 | 7 | 0 | 2 | 3 | 18 |
| weave | 12 | column | mixed | 128 | 144 | 8596 | 0 | 0 | 0 | 0 | 0 | 0 |
| weave | 12 | column | park | 128 | 144 | 8788 | 0 | 0 | 192 | 0 | 0 | 0 |
| weave | 12 | column | thread | 128 | 144 | 8596 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 120 | row | mixed | 1208 | 10830 | 75512 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 120 | row | park | 1208 | 3750 | 77432 | 60 | 60 | 1920 | 0 | 0 | 0 |
| braid | 120 | row | thread | 1208 | 3750 | 75512 | 60 | 60 | 0 | 1 | 0 | 0 |
| braid | 120 | column | mixed | 1208 | 14400 | 63412 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 120 | column | park | 1208 | 14400 | 65332 | 0 | 0 | 1920 | 0 | 0 | 0 |
| braid | 120 | column | thread | 1208 | 14400 | 63412 | 0 | 0 | 0 | 0 | 0 | 0 |
| weave | 120 | row | mixed | 1208 | 7290 | 75512 | 0 | 0 | 0 | 0 | 0 | 0 |
| weave | 120 | row | park | 1208 | 240 | 77432 | 90 | 61 | 1920 | 0 | 0 | 0 |
| weave | 120 | row | thread | 1208 | 240 | 75512 | 90 | 61 | 0 | 2 | 5 | 300 |
| weave | 120 | column | mixed | 1208 | 14400 | 63412 | 0 | 0 | 0 | 0 | 0 | 0 |
| weave | 120 | column | park | 1208 | 14400 | 65332 | 0 | 0 | 1920 | 0 | 0 | 0 |
| weave | 120 | column | thread | 1208 | 14400 | 63412 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross | 8 | row | mixed | 68 | 31 | 6996 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross | 8 | row | park | 68 | 9 | 7124 | 4 | 4 | 128 | 0 | 0 | 0 |
| cross | 8 | row | thread | 68 | 9 | 6996 | 4 | 4 | 0 | 1 | 0 | 0 |
| cross | 8 | column | mixed | 68 | 55 | 6648 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross | 8 | column | park | 68 | 55 | 6776 | 0 | 0 | 128 | 0 | 0 | 0 |
| cross | 8 | column | thread | 68 | 55 | 6648 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 8 | row | mixed | 56 | 34 | 6996 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 8 | row | park | 56 | 12 | 7124 | 4 | 4 | 128 | 0 | 0 | 0 |
| cross-deep | 8 | row | thread | 56 | 12 | 6996 | 4 | 4 | 0 | 1 | 0 | 0 |
| cross-deep | 8 | column | mixed | 56 | 58 | 6488 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 8 | column | park | 56 | 58 | 6616 | 1 | 1 | 128 | 0 | 0 | 0 |
| cross-deep | 8 | column | thread | 56 | 58 | 6488 | 1 | 1 | 0 | 1 | 0 | 0 |
| cross | 120 | row | mixed | 964 | 7171 | 54036 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross | 120 | row | park | 964 | 121 | 55956 | 60 | 60 | 1920 | 0 | 0 | 0 |
| cross | 120 | row | thread | 964 | 121 | 54036 | 60 | 60 | 0 | 1 | 0 | 0 |
| cross | 120 | column | mixed | 964 | 14251 | 51960 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross | 120 | column | park | 964 | 14251 | 53880 | 0 | 0 | 1920 | 0 | 0 | 0 |
| cross | 120 | column | thread | 964 | 14251 | 51960 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 120 | row | mixed | 784 | 7230 | 54036 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 120 | row | park | 784 | 180 | 55956 | 60 | 60 | 1920 | 0 | 0 | 0 |
| cross-deep | 120 | row | thread | 784 | 180 | 54036 | 60 | 60 | 0 | 1 | 0 | 0 |
| cross-deep | 120 | column | mixed | 784 | 14310 | 50168 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 120 | column | park | 784 | 14310 | 52088 | 1 | 1 | 1920 | 0 | 0 | 0 |
| cross-deep | 120 | column | thread | 784 | 14310 | 50168 | 1 | 1 | 0 | 1 | 0 | 0 |
| expire | 4 | row | mixed | 16 | 3 | 4624 | 0 | 0 | 0 | 0 | 0 | 0 |
| expire | 4 | row | park | 16 | 3 | 4624 | 1 | 1 | 64 | 0 | 0 | 0 |
| expire | 4 | row | thread | 16 | 3 | 4624 | 1 | 1 | 0 | 1 | 0 | 0 |
| expire | 4 | column | mixed | 16 | 3 | 4680 | 0 | 0 | 0 | 0 | 0 | 0 |
| expire | 4 | column | park | 16 | 3 | 4680 | 0 | 0 | 64 | 0 | 0 | 0 |
| expire | 4 | column | thread | 16 | 3 | 4680 | 0 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | row | mixed | 14 | 2 | 4624 | 0 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | row | park | 14 | 2 | 4624 | 0 | 0 | 64 | 0 | 0 | 0 |
| release | 4 | row | thread | 14 | 2 | 4624 | 0 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | column | mixed | 14 | 4 | 4680 | 0 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | column | park | 14 | 4 | 4680 | 0 | 0 | 64 | 0 | 0 | 0 |
| release | 4 | column | thread | 14 | 4 | 4680 | 0 | 0 | 0 | 0 | 0 | 0 |

## Pressure

Each budget is an observed peak or its immediate predecessor, deduplicated
within a family and directory. Unpublished counts remain excluded.

| Directory | Plan | Attempts | Refusals | Interrupted-events |
| --- | --- | --- | --- | --- |
| control | mixed | 32 | 8 | 5128 |
| control | park | 32 | 24 | 15384 |
| control | thread | 32 | 8 | 5128 |
| limited | mixed | 32 | 0 | 0 |
| limited | park | 32 | 0 | 0 |
| limited | thread | 32 | 0 | 0 |
| ordered | mixed | 32 | 8 | 5128 |
| ordered | park | 32 | 24 | 15384 |
| ordered | thread | 32 | 8 | 5128 |

## Compact graph

Only a matching integer and RDF datatype count as a successful call.

| Scope | Plan | OK | Attempts | Memory | Timeouts |
| --- | --- | --- | --- | --- | --- |
| classes | contact-mixed | 728 | 736 | 8 | 0 |
| classes | contact-park | 728 | 736 | 8 | 0 |
| classes | contact-thread | 728 | 736 | 8 | 0 |
| 64 | contact-mixed | 64 | 64 | 0 | 0 |
| 64 | contact-park | 64 | 64 | 0 | 0 |
| 64 | contact-thread | 64 | 64 | 0 | 0 |
| 128 | contact-mixed | 64 | 64 | 0 | 0 |
| 128 | contact-park | 64 | 64 | 0 | 0 |
| 128 | contact-thread | 64 | 64 | 0 | 0 |

The following comparisons use the first embedded attempt on matched active
labels. Visits are Mixed and Thread, with Park matching Thread. Lower and Higher
compare charged peaks with Park. Above-M compares Thread with Mixed.
Active means the short-key path ran. Lists, Passes and Moves count directory work.

| Scope | Axis | Matched | Events | Mixed | Thread | Lower | Higher | Above-M | Active | Jobs | Lists | Passes | Moves |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | row | 81 | 453686 | 31074 | 30223 | 57 | 0 | 0 | 81 | 34 | 33 | 0 | 0 |
| classes | column | 81 | 453686 | 31093 | 30177 | 58 | 0 | 0 | 81 | 39 | 33 | 0 | 0 |
| 64 | row | 8 | 19466634 | 608330 | 608325 | 4 | 0 | 1 | 6 | 2 | 1 | 0 | 0 |
| 64 | column | 8 | 19466634 | 604624 | 604623 | 3 | 0 | 2 | 6 | 1 | 0 | 0 | 0 |
| 128 | row | 8 | 19466634 | 608330 | 608325 | 4 | 0 | 1 | 6 | 2 | 1 | 0 | 0 |
| 128 | column | 8 | 19466634 | 604624 | 604623 | 3 | 0 | 2 | 6 | 1 | 0 | 0 | 0 |

The next table covers every matched 128 MiB degree label and each class with
at least one job. Charged peaks and scheduler payloads are in bytes.

| Scope | Label | Axis | Mixed | Thread | Mixed-B | Park-B | Thread-B | Heap | Extra | Jobs | Moves |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | class-01-grand | column | 7029 | 6757 | 274912 | 275152 | 274912 | 240 | 0 | 2 | 0 |
| classes | class-01-grand | row | 7029 | 6757 | 274912 | 275152 | 274912 | 240 | 0 | 2 | 0 |
| classes | class-01-parent | column | 36 | 36 | 235172 | 235172 | 235172 | 208 | 0 | 1 | 0 |
| classes | class-01-parent | row | 36 | 36 | 235172 | 235172 | 235172 | 208 | 0 | 1 | 0 |
| classes | class-01-parent-bag | column | 36 | 36 | 235172 | 235172 | 235172 | 208 | 0 | 1 | 0 |
| classes | class-01-parent-bag | row | 36 | 36 | 235172 | 235172 | 235172 | 208 | 0 | 1 | 0 |
| classes | class-01-parent-inverse | column | 36 | 36 | 235172 | 235172 | 235172 | 208 | 0 | 1 | 0 |
| classes | class-01-parent-inverse | row | 36 | 36 | 235172 | 235172 | 235172 | 208 | 0 | 1 | 0 |
| classes | class-02-parent | column | 8 | 6 | 93316 | 93348 | 93316 | 32 | 0 | 1 | 0 |
| classes | class-02-parent | row | 8 | 6 | 93316 | 93348 | 93316 | 32 | 0 | 1 | 0 |
| classes | class-04-grand | column | 962 | 896 | 77700 | 77736 | 77700 | 368 | 0 | 1 | 0 |
| classes | class-04-grand | row | 962 | 896 | 77700 | 77736 | 77700 | 368 | 0 | 1 | 0 |
| classes | class-04-parent | column | 926 | 926 | 213728 | 216256 | 213728 | 2528 | 0 | 1 | 0 |
| classes | class-04-parent | row | 926 | 926 | 213728 | 216256 | 213728 | 2528 | 0 | 1 | 0 |
| classes | class-07-parent | column | 231 | 231 | 81292 | 83500 | 81292 | 2208 | 0 | 1 | 0 |
| classes | class-07-parent | row | 231 | 231 | 81292 | 83500 | 81292 | 2208 | 0 | 1 | 0 |
| classes | class-08-grand | column | 211 | 153 | 40632 | 40668 | 40632 | 368 | 0 | 1 | 0 |
| classes | class-08-grand | row | 211 | 153 | 40632 | 40668 | 40632 | 368 | 0 | 1 | 0 |
| classes | class-08-parent | column | 209 | 209 | 69736 | 70536 | 69736 | 800 | 0 | 1 | 0 |
| classes | class-08-parent | row | 209 | 209 | 69736 | 70536 | 69736 | 800 | 0 | 1 | 0 |
| classes | sibling-01 | column | 3484 | 3348 | 232388 | 232388 | 232388 | 32 | 0 | 1 | 0 |
| classes | sibling-01 | row | 3484 | 3348 | 232388 | 232388 | 232388 | 32 | 0 | 1 | 0 |
| classes | sibling-03 | column | 953 | 887 | 67444 | 67444 | 67444 | 32 | 0 | 1 | 0 |
| classes | sibling-03 | row | 953 | 887 | 67444 | 67444 | 67444 | 32 | 0 | 1 | 0 |
| classes | sibling-06 | column | 203 | 145 | 31684 | 31684 | 31684 | 32 | 0 | 1 | 0 |
| classes | sibling-06 | row | 203 | 145 | 31684 | 31684 | 31684 | 32 | 0 | 1 | 0 |
| classes | sibling-09 | column | 290 | 283 | 33500 | 33532 | 33500 | 32 | 0 | 1 | 0 |
| classes | sibling-09 | row | 290 | 283 | 33500 | 33532 | 33500 | 32 | 0 | 1 | 0 |
| classes | sibling-10 | column | 277 | 276 | 31240 | 31272 | 31240 | 32 | 0 | 1 | 0 |
| classes | sibling-10 | row | 277 | 276 | 31240 | 31272 | 31240 | 32 | 0 | 1 | 0 |
| classes | sibling-11 | column | 505 | 505 | 52204 | 52236 | 52204 | 32 | 0 | 1 | 0 |
| classes | sibling-11 | row | 505 | 505 | 52204 | 52236 | 52204 | 32 | 0 | 1 | 0 |
| classes | sibling-14 | column | 249 | 248 | 24204 | 24236 | 24204 | 32 | 0 | 1 | 0 |
| classes | sibling-14 | row | 249 | 248 | 24204 | 24236 | 24204 | 32 | 0 | 1 | 0 |
| classes | sibling-16 | column | 243 | 232 | 24036 | 24068 | 24036 | 32 | 0 | 1 | 0 |
| classes | sibling-16 | row | 243 | 232 | 24036 | 24068 | 24036 | 32 | 0 | 1 | 0 |
| classes | sibling-17 | column | 308 | 307 | 79316 | 79348 | 79316 | 32 | 0 | 1 | 0 |
| classes | sibling-17 | row | 308 | 307 | 79316 | 79348 | 79316 | 32 | 0 | 1 | 0 |
| classes | sibling-18 | column | 236 | 235 | 26844 | 26844 | 26844 | 32 | 0 | 1 | 0 |
| classes | sibling-18 | row | 236 | 235 | 26844 | 26844 | 26844 | 32 | 0 | 1 | 0 |
| classes | sibling-20 | column | 213 | 213 | 49348 | 49380 | 49348 | 32 | 0 | 1 | 0 |
| classes | sibling-20 | row | 213 | 213 | 49348 | 49380 | 49348 | 32 | 0 | 1 | 0 |
| classes | sibling-22 | column | 123 | 88 | 23372 | 23404 | 23372 | 32 | 0 | 1 | 0 |
| classes | sibling-22 | row | 123 | 88 | 23372 | 23404 | 23372 | 32 | 0 | 1 | 0 |
| classes | sibling-23 | column | 206 | 181 | 36804 | 36836 | 36804 | 32 | 0 | 1 | 0 |
| classes | sibling-23 | row | 206 | 181 | 36804 | 36836 | 36804 | 32 | 0 | 1 | 0 |
| classes | sibling-26 | column | 401 | 400 | 77404 | 77436 | 77404 | 32 | 0 | 1 | 0 |
| classes | sibling-26 | row | 401 | 400 | 77404 | 77436 | 77404 | 32 | 0 | 1 | 0 |
| classes | sibling-28 | column | 154 | 149 | 23280 | 23312 | 23280 | 32 | 0 | 1 | 0 |
| classes | sibling-28 | row | 154 | 149 | 23280 | 23312 | 23280 | 32 | 0 | 1 | 0 |
| classes | sibling-29 | column | 177 | 177 | 23028 | 23060 | 23028 | 32 | 0 | 1 | 0 |
| classes | sibling-29 | row | 177 | 177 | 23028 | 23060 | 23028 | 32 | 0 | 1 | 0 |
| classes | sibling-30 | column | 210 | 199 | 49500 | 49532 | 49500 | 32 | 0 | 1 | 0 |
| classes | sibling-30 | row | 210 | 199 | 49500 | 49532 | 49500 | 32 | 0 | 1 | 0 |
| classes | sibling-37 | column | 71 | 26 | 19260 | 19292 | 19260 | 32 | 0 | 1 | 0 |
| classes | sibling-37 | row | 71 | 26 | 19260 | 19292 | 19260 | 32 | 0 | 1 | 0 |
| classes | sibling-38 | column | 117 | 92 | 21020 | 21052 | 21020 | 32 | 0 | 1 | 0 |
| classes | sibling-38 | row | 117 | 92 | 21020 | 21052 | 21020 | 32 | 0 | 1 | 0 |
| classes | sibling-39 | column | 151 | 132 | 31380 | 31412 | 31380 | 32 | 0 | 1 | 0 |
| classes | sibling-39 | row | 151 | 132 | 31380 | 31412 | 31380 | 32 | 0 | 1 | 0 |
| classes | sibling-40 | column | 118 | 113 | 18472 | 18472 | 18472 | 32 | 0 | 1 | 0 |
| classes | sibling-40 | row | 118 | 113 | 18472 | 18472 | 18472 | 32 | 0 | 1 | 0 |
| classes | triangles-closure | column | 134 | 69 | 16276 | 16708 | 16276 | 432 | 0 | 6 | 0 |
| classes | triangles-closure | row | 134 | 134 | 17116 | 17548 | 17116 | 432 | 0 | 2 | 0 |
| classes | zone-03 | column | 87 | 87 | 116076 | 121132 | 116076 | 5056 | 0 | 1 | 0 |
| 128 | neighbors-in-in | column | 4967 | 4967 | 2202912 | 2202912 | 2202912 | 123664 | 0 | 0 | 0 |
| 128 | neighbors-in-in | row | 4962 | 4962 | 2520848 | 2644512 | 2520848 | 123664 | 0 | 0 | 0 |
| 128 | neighbors-in-out | column | 642 | 642 | 918736 | 918736 | 918736 | 29184 | 0 | 0 | 0 |
| 128 | neighbors-in-out | row | 642 | 642 | 918736 | 918736 | 918736 | 29184 | 0 | 0 | 0 |
| 128 | neighbors-out-in | column | 7179 | 7179 | 1062516 | 1062516 | 1062516 | 29184 | 0 | 0 | 0 |
| 128 | neighbors-out-in | row | 7179 | 7179 | 1062516 | 1062516 | 1062516 | 29184 | 0 | 0 | 0 |
| 128 | neighbors-out-out | column | 855 | 855 | 646300 | 675484 | 646300 | 29184 | 0 | 0 | 0 |
| 128 | neighbors-out-out | row | 866 | 866 | 559384 | 560568 | 559384 | 29184 | 0 | 0 | 0 |
| 128 | subClassOf-in-in | column | 78138 | 78138 | 18296652 | 18948332 | 18296652 | 651680 | 0 | 0 | 0 |
| 128 | subClassOf-in-in | row | 81634 | 81630 | 19914928 | 20566608 | 19914928 | 651680 | 0 | 1 | 0 |
| 128 | subClassOf-in-out | column | 53478 | 53478 | 22146164 | 22797844 | 22146164 | 651680 | 0 | 0 | 0 |
| 128 | subClassOf-in-out | row | 53478 | 53478 | 22146164 | 22797844 | 22146164 | 651680 | 0 | 0 | 0 |
| 128 | subClassOf-out-in | column | 294341 | 294340 | 25075672 | 25727352 | 25727352 | 651680 | 651680 | 1 | 0 |
| 128 | subClassOf-out-in | row | 294341 | 294340 | 25075672 | 25727352 | 25727352 | 651680 | 651680 | 1 | 0 |
| 128 | subClassOf-out-out | column | 165024 | 165024 | 49651512 | 50384248 | 50384248 | 2126032 | 2126032 | 0 | 0 |
| 128 | subClassOf-out-out | row | 165228 | 165228 | 47816504 | 47816504 | 47816504 | 2126032 | 2126032 | 0 | 0 |

### Worker measurements

RSS and charge are distinct high-water marks in bytes. Rate counts verified
answers per total wall second. Native request quantiles in milliseconds are
nearest-rank over matched successful attempts. Filesystem caches were shared.

Class workers have no separate RSS sample. Degree labels identify the memory limit in MiB.

| Panel | MiB | Mode | Axis | Plan | OK | Attempts | Memory | Timeouts | RSS | Charge | Matched | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | 128 | http | column | contact-mixed | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 90.034 | 5.688 | 28.071 | 196.160 |
| classes | 128 | http | row | contact-mixed | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 79.711 | 5.895 | 33.776 | 206.227 |
| classes | 128 | http | column | contact-park | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 104.016 | 3.155 | 28.308 | 203.473 |
| classes | 128 | http | row | contact-park | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 79.106 | 4.625 | 32.368 | 217.736 |
| classes | 128 | http | column | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 100.061 | 3.016 | 38.608 | 215.697 |
| classes | 128 | http | row | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 98.747 | 3.050 | 42.877 | 247.904 |
| classes | 128 | ids | column | contact-mixed | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 103.368 | 4.828 | 31.075 | 193.474 |
| classes | 128 | ids | row | contact-mixed | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 75.183 | 5.235 | 27.587 | 212.862 |
| classes | 128 | ids | column | contact-park | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 120.272 | 1.273 | 39.869 | 191.999 |
| classes | 128 | ids | row | contact-park | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 95.492 | 4.797 | 34.676 | 206.724 |
| classes | 128 | ids | column | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 126.182 | 1.409 | 29.826 | 210.232 |
| classes | 128 | ids | row | contact-thread | 182 | 184 | 2 | 0 | — | 5508048 | 182 | 109.878 | 1.660 | 35.708 | 233.733 |
| 64 | 64 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 71581696 | 47816504 | 16 | 0.879 | 108.845 | 3981.914 | 3981.914 |
| 64 | 64 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 73072640 | 47816504 | 16 | 0.974 | 34.829 | 3382.408 | 3382.408 |
| 64 | 64 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 73302016 | 49651512 | 16 | 0.962 | 51.864 | 3485.863 | 3485.863 |
| 64 | 64 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 77316096 | 49651512 | 16 | 0.787 | 39.981 | 4125.162 | 4125.162 |
| 64 | 64 | ids | row | contact-park | 16 | 16 | 0 | 0 | 70352896 | 47816504 | 16 | 1.004 | 41.122 | 3176.001 | 3176.001 |
| 64 | 64 | http | row | contact-park | 16 | 16 | 0 | 0 | 79216640 | 47816504 | 16 | 0.822 | 64.212 | 4141.407 | 4141.407 |
| 64 | 64 | http | column | contact-park | 16 | 16 | 0 | 0 | 77414400 | 50384248 | 16 | 0.867 | 49.691 | 4114.026 | 4114.026 |
| 64 | 64 | ids | column | contact-park | 16 | 16 | 0 | 0 | 70057984 | 50384248 | 16 | 0.841 | 28.203 | 3989.517 | 3989.517 |
| 64 | 64 | ids | row | contact-thread | 16 | 16 | 0 | 0 | 77545472 | 47816504 | 16 | 0.883 | 30.233 | 3765.881 | 3765.881 |
| 64 | 64 | http | row | contact-thread | 16 | 16 | 0 | 0 | 71090176 | 47816504 | 16 | 1.043 | 28.830 | 3042.406 | 3042.406 |
| 64 | 64 | http | column | contact-thread | 16 | 16 | 0 | 0 | 73285632 | 50384248 | 16 | 1.146 | 23.045 | 2839.863 | 2839.863 |
| 64 | 64 | ids | column | contact-thread | 16 | 16 | 0 | 0 | 76267520 | 50384248 | 16 | 1.142 | 27.447 | 2757.686 | 2757.686 |
| 128 | 128 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 67125248 | 47816504 | 16 | 1.207 | 25.904 | 2789.590 | 2789.590 |
| 128 | 128 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 72728576 | 47816504 | 16 | 1.161 | 22.448 | 2783.948 | 2783.948 |
| 128 | 128 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 74399744 | 49651512 | 16 | 1.271 | 20.692 | 2578.154 | 2578.154 |
| 128 | 128 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 72974336 | 49651512 | 16 | 1.238 | 23.331 | 2922.871 | 2922.871 |
| 128 | 128 | ids | row | contact-park | 16 | 16 | 0 | 0 | 73990144 | 47816504 | 16 | 1.353 | 18.591 | 2502.991 | 2502.991 |
| 128 | 128 | http | row | contact-park | 16 | 16 | 0 | 0 | 71598080 | 47816504 | 16 | 1.433 | 20.302 | 2222.492 | 2222.492 |
| 128 | 128 | http | column | contact-park | 16 | 16 | 0 | 0 | 71942144 | 50384248 | 16 | 1.398 | 22.043 | 2176.115 | 2176.115 |
| 128 | 128 | ids | column | contact-park | 16 | 16 | 0 | 0 | 71991296 | 50384248 | 16 | 1.340 | 19.923 | 2325.758 | 2325.758 |
| 128 | 128 | ids | row | contact-thread | 16 | 16 | 0 | 0 | 71401472 | 47816504 | 16 | 1.251 | 114.210 | 2273.073 | 2273.073 |
| 128 | 128 | http | row | contact-thread | 16 | 16 | 0 | 0 | 77430784 | 47816504 | 16 | 1.226 | 25.573 | 2718.919 | 2718.919 |
| 128 | 128 | http | column | contact-thread | 16 | 16 | 0 | 0 | 74203136 | 50384248 | 16 | 1.209 | 28.821 | 2684.232 | 2684.232 |
| 128 | 128 | ids | column | contact-thread | 16 | 16 | 0 | 0 | 73089024 | 50384248 | 16 | 1.214 | 20.166 | 2605.034 | 2605.034 |

Each worker receives two consecutive calls per label. The next table
keeps labels completed on both calls without a restart under every arm.
The first call can benefit from earlier labels and filesystem caches.
Values are milliseconds. F and R denote first and repeated calls.

| Panel | Mode | Sweep | Plan | Labels | F50 | F95 | F99 | R50 | R95 | R99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | ids | row | contact-mixed | 91 | 5.329 | 33.258 | 318.128 | 5.182 | 27.587 | 212.862 |
| classes | ids | row | contact-park | 91 | 4.887 | 34.676 | 216.901 | 4.797 | 35.950 | 206.724 |
| classes | ids | row | contact-thread | 91 | 1.798 | 42.718 | 240.937 | 1.531 | 35.708 | 233.733 |
| classes | ids | column | contact-mixed | 91 | 4.956 | 33.676 | 199.420 | 4.794 | 31.075 | 193.474 |
| classes | ids | column | contact-park | 91 | 1.474 | 51.434 | 205.208 | 1.132 | 39.869 | 191.999 |
| classes | ids | column | contact-thread | 91 | 1.414 | 29.826 | 241.462 | 1.347 | 36.338 | 210.232 |
| classes | http | row | contact-mixed | 91 | 6.003 | 36.480 | 206.227 | 5.822 | 33.776 | 210.027 |
| classes | http | row | contact-park | 91 | 5.013 | 46.968 | 348.725 | 4.142 | 32.368 | 217.736 |
| classes | http | row | contact-thread | 91 | 3.248 | 46.858 | 276.476 | 2.780 | 42.877 | 247.904 |
| classes | http | column | contact-mixed | 91 | 5.801 | 32.380 | 201.923 | 5.674 | 28.071 | 196.160 |
| classes | http | column | contact-park | 91 | 3.155 | 30.154 | 203.473 | 3.207 | 28.308 | 224.669 |
| classes | http | column | contact-thread | 91 | 2.923 | 45.670 | 220.997 | 3.030 | 38.608 | 215.697 |
| 64 | ids | row | contact-mixed | 8 | 108.845 | 3795.399 | 3795.399 | 23.584 | 3981.914 | 3981.914 |
| 64 | ids | row | contact-park | 8 | 41.122 | 3047.707 | 3047.707 | 23.244 | 3176.001 | 3176.001 |
| 64 | ids | row | contact-thread | 8 | 30.233 | 3712.549 | 3712.549 | 27.889 | 3765.881 | 3765.881 |
| 64 | ids | column | contact-mixed | 8 | 27.356 | 4125.162 | 4125.162 | 39.981 | 4075.498 | 4075.498 |
| 64 | ids | column | contact-park | 8 | 28.203 | 3611.700 | 3611.700 | 27.220 | 3989.517 | 3989.517 |
| 64 | ids | column | contact-thread | 8 | 25.276 | 2698.940 | 2698.940 | 27.447 | 2757.686 | 2757.686 |
| 64 | http | row | contact-mixed | 8 | 34.378 | 3382.408 | 3382.408 | 34.829 | 3130.736 | 3130.736 |
| 64 | http | row | contact-park | 8 | 64.212 | 3830.790 | 3830.790 | 56.079 | 4141.407 | 4141.407 |
| 64 | http | row | contact-thread | 8 | 28.830 | 2978.376 | 2978.376 | 28.634 | 3042.406 | 3042.406 |
| 64 | http | column | contact-mixed | 8 | 51.864 | 3140.218 | 3140.218 | 44.356 | 3485.863 | 3485.863 |
| 64 | http | column | contact-park | 8 | 36.320 | 3485.053 | 3485.053 | 49.691 | 4114.026 | 4114.026 |
| 64 | http | column | contact-thread | 8 | 22.329 | 2736.327 | 2736.327 | 23.045 | 2839.863 | 2839.863 |
| 128 | ids | row | contact-mixed | 8 | 24.763 | 2440.104 | 2440.104 | 25.904 | 2789.590 | 2789.590 |
| 128 | ids | row | contact-park | 8 | 18.120 | 2363.227 | 2363.227 | 18.591 | 2502.991 | 2502.991 |
| 128 | ids | row | contact-thread | 8 | 21.447 | 2273.073 | 2273.073 | 114.210 | 2244.824 | 2244.824 |
| 128 | ids | column | contact-mixed | 8 | 21.389 | 2476.654 | 2476.654 | 23.331 | 2922.871 | 2922.871 |
| 128 | ids | column | contact-park | 8 | 18.637 | 2265.124 | 2265.124 | 19.923 | 2325.758 | 2325.758 |
| 128 | ids | column | contact-thread | 8 | 20.166 | 2605.034 | 2605.034 | 20.054 | 2525.535 | 2525.535 |
| 128 | http | row | contact-mixed | 8 | 22.448 | 2783.948 | 2783.948 | 22.098 | 2705.144 | 2705.144 |
| 128 | http | row | contact-park | 8 | 20.302 | 2222.492 | 2222.492 | 19.907 | 2173.014 | 2173.014 |
| 128 | http | row | contact-thread | 8 | 21.254 | 2718.919 | 2718.919 | 25.573 | 2439.269 | 2439.269 |
| 128 | http | column | contact-mixed | 8 | 20.643 | 2578.154 | 2578.154 | 20.692 | 2429.939 | 2429.939 |
| 128 | http | column | contact-park | 8 | 22.043 | 2119.959 | 2119.959 | 21.063 | 2176.115 | 2176.115 |
| 128 | http | column | contact-thread | 8 | 22.106 | 2684.232 | 2684.232 | 28.821 | 2560.713 | 2560.713 |

## Paired budgets

Each entry gives status / charged peak / paid events / settled visits.
A stop discards every partial credit.

| Directory | Family | Limit | mixed | park | thread |
| --- | --- | --- | --- | --- | --- |
| control | alias | 55407 | stop / 49264 / 513 / 64 | stop / 51296 / 513 / 64 | stop / 49264 / 513 / 64 |
| control | alias | 55408 | ok / 55408 / 766 / 15876 | stop / 51296 / 513 / 64 | ok / 55408 / 766 / 128 |
| control | alias | 57439 | ok / 55408 / 766 / 15876 | stop / 51296 / 513 / 64 | ok / 55408 / 766 / 128 |
| control | alias | 57440 | ok / 55408 / 766 / 15876 | ok / 57440 / 766 / 128 | ok / 55408 / 766 / 128 |
| control | alias-deep | 55407 | stop / 49264 / 513 / 64 | stop / 51296 / 513 / 64 | stop / 49264 / 513 / 64 |
| control | alias-deep | 55408 | ok / 55408 / 766 / 16002 | stop / 51296 / 513 / 64 | ok / 55408 / 766 / 254 |
| control | alias-deep | 57439 | ok / 55408 / 766 / 16002 | stop / 51296 / 513 / 64 | ok / 55408 / 766 / 254 |
| control | alias-deep | 57440 | ok / 55408 / 766 / 16002 | ok / 57440 / 766 / 254 | ok / 55408 / 766 / 254 |
| control | braid | 75511 | stop / 61176 / 1025 / 98 | stop / 63096 / 1025 / 98 | stop / 61176 / 1025 / 98 |
| control | braid | 75512 | ok / 75512 / 1208 / 10830 | stop / 63096 / 1025 / 98 | ok / 75512 / 1208 / 3750 |
| control | braid | 77431 | ok / 75512 / 1208 / 10830 | stop / 63096 / 1025 / 98 | ok / 75512 / 1208 / 3750 |
| control | braid | 77432 | ok / 75512 / 1208 / 10830 | ok / 77432 / 1208 / 3750 | ok / 75512 / 1208 / 3750 |
| control | cross | 54035 | stop / 47892 / 513 / 68 | stop / 49812 / 513 / 68 | stop / 47892 / 513 / 68 |
| control | cross | 54036 | ok / 54036 / 964 / 7171 | stop / 49812 / 513 / 68 | ok / 54036 / 964 / 121 |
| control | cross | 55955 | ok / 54036 / 964 / 7171 | stop / 49812 / 513 / 68 | ok / 54036 / 964 / 121 |
| control | cross | 55956 | ok / 54036 / 964 / 7171 | ok / 55956 / 964 / 121 | ok / 54036 / 964 / 121 |
| control | cross-deep | 54035 | stop / 47892 / 513 / 68 | stop / 49812 / 513 / 68 | stop / 47892 / 513 / 68 |
| control | cross-deep | 54036 | ok / 54036 / 784 / 7230 | stop / 49812 / 513 / 68 | ok / 54036 / 784 / 180 |
| control | cross-deep | 55955 | ok / 54036 / 784 / 7230 | stop / 49812 / 513 / 68 | ok / 54036 / 784 / 180 |
| control | cross-deep | 55956 | ok / 54036 / 784 / 7230 | ok / 55956 / 784 / 180 | ok / 54036 / 784 / 180 |
| control | deep | 55351 | stop / 49208 / 513 / 64 | stop / 51240 / 513 / 64 | stop / 49208 / 513 / 64 |
| control | deep | 55352 | ok / 55352 / 766 / 16129 | stop / 51240 / 513 / 64 | ok / 55352 / 766 / 254 |
| control | deep | 57383 | ok / 55352 / 766 / 16129 | stop / 51240 / 513 / 64 | ok / 55352 / 766 / 254 |
| control | deep | 57384 | ok / 55352 / 766 / 16129 | ok / 57384 / 766 / 254 | ok / 55352 / 766 / 254 |
| control | missing | 55351 | stop / 49208 / 513 / 64 | stop / 51240 / 513 / 64 | stop / 49208 / 513 / 64 |
| control | missing | 55352 | ok / 55352 / 766 / 16003 | stop / 51240 / 513 / 64 | ok / 55352 / 766 / 128 |
| control | missing | 57383 | ok / 55352 / 766 / 16003 | stop / 51240 / 513 / 64 | ok / 55352 / 766 / 128 |
| control | missing | 57384 | ok / 55352 / 766 / 16003 | ok / 57384 / 766 / 128 | ok / 55352 / 766 / 128 |
| control | weave | 75511 | stop / 61176 / 1025 / 98 | stop / 63096 / 1025 / 98 | stop / 61176 / 1025 / 98 |
| control | weave | 75512 | ok / 75512 / 1208 / 7290 | stop / 63096 / 1025 / 98 | ok / 75512 / 1208 / 240 |
| control | weave | 77431 | ok / 75512 / 1208 / 7290 | stop / 63096 / 1025 / 98 | ok / 75512 / 1208 / 240 |
| control | weave | 77432 | ok / 75512 / 1208 / 7290 | ok / 77432 / 1208 / 240 | ok / 75512 / 1208 / 240 |
| limited | alias | 53359 | ok / 51312 / 766 / 15876 | ok / 53344 / 766 / 128 | ok / 51312 / 766 / 128 |
| limited | alias | 53360 | ok / 53360 / 766 / 15876 | ok / 53344 / 766 / 128 | ok / 53360 / 766 / 128 |
| limited | alias | 55391 | ok / 53360 / 766 / 15876 | ok / 53344 / 766 / 128 | ok / 53360 / 766 / 128 |
| limited | alias | 55392 | ok / 53360 / 766 / 15876 | ok / 55392 / 766 / 128 | ok / 53360 / 766 / 128 |
| limited | alias-deep | 53359 | ok / 51312 / 766 / 16002 | ok / 53344 / 766 / 254 | ok / 51312 / 766 / 254 |
| limited | alias-deep | 53360 | ok / 53360 / 766 / 16002 | ok / 53344 / 766 / 254 | ok / 53360 / 766 / 254 |
| limited | alias-deep | 55391 | ok / 53360 / 766 / 16002 | ok / 53344 / 766 / 254 | ok / 53360 / 766 / 254 |
| limited | alias-deep | 55392 | ok / 53360 / 766 / 16002 | ok / 55392 / 766 / 254 | ok / 53360 / 766 / 254 |
| limited | braid | 71415 | ok / 67320 / 1208 / 10830 | ok / 69240 / 1208 / 3750 | ok / 67320 / 1208 / 3750 |
| limited | braid | 71416 | ok / 71416 / 1208 / 10830 | ok / 69240 / 1208 / 3750 | ok / 71416 / 1208 / 3750 |
| limited | braid | 73335 | ok / 71416 / 1208 / 10830 | ok / 69240 / 1208 / 3750 | ok / 71416 / 1208 / 3750 |
| limited | braid | 73336 | ok / 71416 / 1208 / 10830 | ok / 73336 / 1208 / 3750 | ok / 71416 / 1208 / 3750 |
| limited | cross | 51987 | ok / 49940 / 964 / 7171 | ok / 51860 / 964 / 121 | ok / 49940 / 964 / 121 |
| limited | cross | 51988 | ok / 51988 / 964 / 7171 | ok / 51860 / 964 / 121 | ok / 51988 / 964 / 121 |
| limited | cross | 53907 | ok / 51988 / 964 / 7171 | ok / 51860 / 964 / 121 | ok / 51988 / 964 / 121 |
| limited | cross | 53908 | ok / 51988 / 964 / 7171 | ok / 53908 / 964 / 121 | ok / 51988 / 964 / 121 |
| limited | cross-deep | 51987 | ok / 49940 / 784 / 7230 | ok / 51860 / 784 / 180 | ok / 49940 / 784 / 180 |
| limited | cross-deep | 51988 | ok / 51988 / 784 / 7230 | ok / 51860 / 784 / 180 | ok / 51988 / 784 / 180 |
| limited | cross-deep | 53907 | ok / 51988 / 784 / 7230 | ok / 51860 / 784 / 180 | ok / 51988 / 784 / 180 |
| limited | cross-deep | 53908 | ok / 51988 / 784 / 7230 | ok / 53908 / 784 / 180 | ok / 51988 / 784 / 180 |
| limited | deep | 53303 | ok / 51256 / 766 / 16129 | ok / 53288 / 766 / 254 | ok / 51256 / 766 / 254 |
| limited | deep | 53304 | ok / 53304 / 766 / 16129 | ok / 53288 / 766 / 254 | ok / 53304 / 766 / 254 |
| limited | deep | 55335 | ok / 53304 / 766 / 16129 | ok / 53288 / 766 / 254 | ok / 53304 / 766 / 254 |
| limited | deep | 55336 | ok / 53304 / 766 / 16129 | ok / 55336 / 766 / 254 | ok / 53304 / 766 / 254 |
| limited | missing | 53303 | ok / 51256 / 766 / 16003 | ok / 53288 / 766 / 128 | ok / 51256 / 766 / 128 |
| limited | missing | 53304 | ok / 53304 / 766 / 16003 | ok / 53288 / 766 / 128 | ok / 53304 / 766 / 128 |
| limited | missing | 55335 | ok / 53304 / 766 / 16003 | ok / 53288 / 766 / 128 | ok / 53304 / 766 / 128 |
| limited | missing | 55336 | ok / 53304 / 766 / 16003 | ok / 55336 / 766 / 128 | ok / 53304 / 766 / 128 |
| limited | weave | 71415 | ok / 67320 / 1208 / 7290 | ok / 69240 / 1208 / 240 | ok / 67320 / 1208 / 240 |
| limited | weave | 71416 | ok / 71416 / 1208 / 7290 | ok / 69240 / 1208 / 240 | ok / 71416 / 1208 / 240 |
| limited | weave | 73335 | ok / 71416 / 1208 / 7290 | ok / 69240 / 1208 / 240 | ok / 71416 / 1208 / 240 |
| limited | weave | 73336 | ok / 71416 / 1208 / 7290 | ok / 73336 / 1208 / 240 | ok / 71416 / 1208 / 240 |
| ordered | alias | 53359 | stop / 47216 / 513 / 64 | stop / 49248 / 513 / 64 | stop / 47216 / 513 / 64 |
| ordered | alias | 53360 | ok / 53360 / 766 / 15876 | stop / 49248 / 513 / 64 | ok / 53360 / 766 / 128 |
| ordered | alias | 55391 | ok / 53360 / 766 / 15876 | stop / 49248 / 513 / 64 | ok / 53360 / 766 / 128 |
| ordered | alias | 55392 | ok / 53360 / 766 / 15876 | ok / 55392 / 766 / 128 | ok / 53360 / 766 / 128 |
| ordered | alias-deep | 53359 | stop / 47216 / 513 / 64 | stop / 49248 / 513 / 64 | stop / 47216 / 513 / 64 |
| ordered | alias-deep | 53360 | ok / 53360 / 766 / 16002 | stop / 49248 / 513 / 64 | ok / 53360 / 766 / 254 |
| ordered | alias-deep | 55391 | ok / 53360 / 766 / 16002 | stop / 49248 / 513 / 64 | ok / 53360 / 766 / 254 |
| ordered | alias-deep | 55392 | ok / 53360 / 766 / 16002 | ok / 55392 / 766 / 254 | ok / 53360 / 766 / 254 |
| ordered | braid | 71415 | stop / 57080 / 1025 / 98 | stop / 59000 / 1025 / 98 | stop / 57080 / 1025 / 98 |
| ordered | braid | 71416 | ok / 71416 / 1208 / 10830 | stop / 59000 / 1025 / 98 | ok / 71416 / 1208 / 3750 |
| ordered | braid | 73335 | ok / 71416 / 1208 / 10830 | stop / 59000 / 1025 / 98 | ok / 71416 / 1208 / 3750 |
| ordered | braid | 73336 | ok / 71416 / 1208 / 10830 | ok / 73336 / 1208 / 3750 | ok / 71416 / 1208 / 3750 |
| ordered | cross | 51987 | stop / 45844 / 513 / 68 | stop / 47764 / 513 / 68 | stop / 45844 / 513 / 68 |
| ordered | cross | 51988 | ok / 51988 / 964 / 7171 | stop / 47764 / 513 / 68 | ok / 51988 / 964 / 121 |
| ordered | cross | 53907 | ok / 51988 / 964 / 7171 | stop / 47764 / 513 / 68 | ok / 51988 / 964 / 121 |
| ordered | cross | 53908 | ok / 51988 / 964 / 7171 | ok / 53908 / 964 / 121 | ok / 51988 / 964 / 121 |
| ordered | cross-deep | 51987 | stop / 45844 / 513 / 68 | stop / 47764 / 513 / 68 | stop / 45844 / 513 / 68 |
| ordered | cross-deep | 51988 | ok / 51988 / 784 / 7230 | stop / 47764 / 513 / 68 | ok / 51988 / 784 / 180 |
| ordered | cross-deep | 53907 | ok / 51988 / 784 / 7230 | stop / 47764 / 513 / 68 | ok / 51988 / 784 / 180 |
| ordered | cross-deep | 53908 | ok / 51988 / 784 / 7230 | ok / 53908 / 784 / 180 | ok / 51988 / 784 / 180 |
| ordered | deep | 53303 | stop / 47160 / 513 / 64 | stop / 49192 / 513 / 64 | stop / 47160 / 513 / 64 |
| ordered | deep | 53304 | ok / 53304 / 766 / 16129 | stop / 49192 / 513 / 64 | ok / 53304 / 766 / 254 |
| ordered | deep | 55335 | ok / 53304 / 766 / 16129 | stop / 49192 / 513 / 64 | ok / 53304 / 766 / 254 |
| ordered | deep | 55336 | ok / 53304 / 766 / 16129 | ok / 55336 / 766 / 254 | ok / 53304 / 766 / 254 |
| ordered | missing | 53303 | stop / 47160 / 513 / 64 | stop / 49192 / 513 / 64 | stop / 47160 / 513 / 64 |
| ordered | missing | 53304 | ok / 53304 / 766 / 16003 | stop / 49192 / 513 / 64 | ok / 53304 / 766 / 128 |
| ordered | missing | 55335 | ok / 53304 / 766 / 16003 | stop / 49192 / 513 / 64 | ok / 53304 / 766 / 128 |
| ordered | missing | 55336 | ok / 53304 / 766 / 16003 | ok / 55336 / 766 / 128 | ok / 53304 / 766 / 128 |
| ordered | weave | 71415 | stop / 57080 / 1025 / 98 | stop / 59000 / 1025 / 98 | stop / 57080 / 1025 / 98 |
| ordered | weave | 71416 | ok / 71416 / 1208 / 7290 | stop / 59000 / 1025 / 98 | ok / 71416 / 1208 / 240 |
| ordered | weave | 73335 | ok / 71416 / 1208 / 7290 | stop / 59000 / 1025 / 98 | ok / 71416 / 1208 / 240 |
| ordered | weave | 73336 | ok / 71416 / 1208 / 7290 | ok / 73336 / 1208 / 240 | ok / 71416 / 1208 / 240 |
