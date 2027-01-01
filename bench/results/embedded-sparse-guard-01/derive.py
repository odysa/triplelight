from pathlib import Path


def choose(name, prefix):
    (row,) = [s for s in Path(name).read_text().splitlines() if s.startswith(prefix)]
    assert row.count("/P30") == 1
    return row


question = choose("extra.in", "multiple_bgps/357\t")
spec = choose("spec", "357 ")
with open("family.in", "x") as out, open("family.spec", "x") as ref:
    for i, pred in enumerate([30, 297, 298, 36, 38, 41, 47, 625]):
        code = str(9000 + i) if i else "357"
        print(
            question.replace("/357\t", "/" + code + "\t").replace(
                "/P30>", "/P" + str(pred) + ">"
            ),
            file=out,
        )
        print(code + spec[3:].replace("/P30 ", "/P" + str(pred) + " "), file=ref)
