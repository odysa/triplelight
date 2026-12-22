"""Prepare one two-column proof of the Markdown manuscript, using a pinned template."""

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MANUSCRIPT = HERE.parent
ROOT = MANUSCRIPT.parents[1]
OUT = ROOT / "tmp/pdfs/triplelight-vldb"
TEMPLATE = {
    "acmart.cls": "2f949e6e3f2a79f2cdc218b9dcdbaa7dd451adb4ee0be1af6dc7ebe00b318ea7",
    "pvldb.sty": "52ad3948f3231b31d2ac90f470c1759e7f96add7b577ec4e267dfbdc87fc4eb2",
    "ACM-Reference-Format.bst": "0590db3b8d255a3af91982ab710f3ace5fcaa52434020c9af8a4f141b00b68f3",
}
BASE = "https://github.com/odysa/triplelight"
REVISION = "e45ad294bd3419c0220c47eb374a7e2f96b47f57"


def convert(markdown):
    command = ["pandoc", "--from=markdown+raw_tex-auto_identifiers", "--to=latex", "--wrap=none",
               "--shift-heading-level-by=-1", "--syntax-highlighting=none"]
    return subprocess.run(command, check=True, text=True, input=markdown,
                          stdout=subprocess.PIPE).stdout.strip()


def cite(text):
    bib = (HERE / "references.bib").read_text(encoding="utf-8")
    references = dict(re.findall(r"^% (\S+)\n@\w+\{(\w+),", bib, re.M))
    used = set()

    def link(match):
        label, url = match.groups()
        if url in references:
            used.add(url)
            return label + r" \cite{" + references[url] + "}"
        if url.startswith(BASE + "/"):
            return match.group()
        if url.startswith("https:"):
            raise ValueError(f"missing bibliographic entry for {url}")
        local = (MANUSCRIPT / url).resolve(strict=True)
        if MANUSCRIPT in local.parents:
            return label
        kind = "tree" if local.is_dir() else "blob"
        return f"[{label}]({BASE}/{kind}/{REVISION}/{local.relative_to(ROOT)})"

    result = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, text)
    if used != references.keys():
        raise ValueError(f"unreferenced bibliography links {references.keys() - used}")
    return result


def table(markdown, number):
    lines = [line.strip("|").split("|") for line in markdown.strip().splitlines()]
    cells = [[col.strip() for col in line] for line in lines]
    if any(len(line) != len(cells[0]) for line in cells):
        raise ValueError(f"inconsistent column count in table {number}")

    def row(fields):
        # Every quantitative row is checked by docs.vldb.evidence before this pass.
        return " & ".join(re.sub(r"`([a-z0-9]+)`", r"\\texttt{\1}", cell)
                          for cell in fields) + r" \\"

    alignment = "l" + "".join("r" if col.endswith(":") else "l" for col in cells[1][1:])
    return "\n".join([
        r"\small\setlength{\tabcolsep}{1.2pt}",
        r"\begin{tabular*}{\columnwidth}{@{\extracolsep{\fill}}" + alignment + r"@{}}",
        r"\toprule", row(cells[0]), r"\midrule",
        *(row(line) for line in cells[2:]), r"\bottomrule", r"\end{tabular*}",
    ])


def illustrations(match):
    kind, number, title, notes, content = match.groups()
    caption = convert(title + r" \normalfont " + notes)
    if kind == "Table":
        material = table(content, number)
        return (r"\begin{table}[tb]" + "\n" + r"\caption{" + caption + "}\n" +
                r"\centering" + "\n" + material + "\n" + r"\end{table}")
    if number == "3":
        if not content.startswith("| Layout | POS MB |"):
            raise ValueError("expected the five checked POS points")
    elif number == "4":
        if not content.startswith("| Layout | Policy |"):
            raise ValueError("expected the checked cache comparison")
    elif number == "5":
        if not content.startswith("| Cases | Typed |"):
            raise ValueError("expected the checked delivery limits")
    elif not content.startswith("```mermaid"):
        raise ValueError(f"expected a diagram for figure {number}")
    drawing = {"1": "weights", "2": "plan", "3": "pareto", "4": "cache", "5": "delivery"}[number]
    return (r"\begin{figure}[tb]" + "\n" + r"\centering\input{" + drawing + "}\n" +
            r"\caption{" + caption + "}\n" + r"\end{figure}")


def prepare(template):
    subprocess.run([sys.executable, "-B", "-m", "docs.vldb.evidence"], check=True, cwd=ROOT)
    source = (MANUSCRIPT / "paper.md").read_text(encoding="utf-8")
    title, abstract, text = cite(source).split("\n\n", 2)
    if abstract != "## Abstract":
        raise ValueError("missing manuscript abstract")
    abstract, body = text.split("\n\n", 1)
    body = re.sub(r"^(##+) \d+(?:\.\d+)?\.? ", r"\1 ", body, flags=re.M)
    body = body.replace("## Artifact guide", r"\section*{Artifact guide}")
    body = re.sub(r"^\*\*(Table|Figure) (\d+)\. ([^*]+)\*\*\s+(.*?)\n\n(.*?)(?=\n\n)",
                  illustrations, body, flags=re.M | re.S)
    latex = convert(body)
    if "mermaid" in latex or "longtable" in latex:
        raise ValueError("missing float conversion")
    latex = latex.replace(r"\begin{verbatim}", "\\begingroup\\small\n\\begin{verbatim}")
    latex = latex.replace(r"\end{verbatim}", "\\end{verbatim}\n\\endgroup")
    main = (HERE / "draft.tex").read_text(encoding="utf-8")
    short = convert(title.removeprefix("# "))
    heading = short.replace(" in RDF", r"\texorpdfstring{\\}{ }in RDF")
    main = main.replace("DRAFT_TITLE", short).replace("DRAFT_TWO_LINES", heading)
    main = main.replace("DRAFT_ABSTRACT", convert(abstract))
    OUT.mkdir(parents=True, exist_ok=True)
    for name, checksum in TEMPLATE.items():
        path = template / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"unexpected template version for {name}")
        shutil.copyfile(path, OUT / name)
    for name in ("weights.tex", "plan.tex", "pareto.tex", "cache.tex", "delivery.tex",
                 "references.bib"):
        shutil.copyfile(HERE / name, OUT / name)
    for figure, source in (("pareto", "pareto"), ("cache", "example.cache_plot"),
                           ("delivery", "delivery")):
        with (OUT / f"{figure}-data.tex").open("w", encoding="utf-8") as data:
            subprocess.run([sys.executable, "-B", "-m", "docs.vldb." + source], check=True,
                           stdout=data, cwd=ROOT)
    (OUT / "body.tex").write_text(latex + "\n", encoding="utf-8")
    (OUT / "triplelight.tex").write_text(main, encoding="utf-8")
    print(f"Prepared {OUT / 'triplelight.tex'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path, help="local checkout of VLDB-Template")
    prepare(parser.parse_args().template)
