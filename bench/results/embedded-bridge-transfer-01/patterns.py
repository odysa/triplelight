"""Fixed test roster. No query outcomes are used to select patterns."""
from pathlib import Path

pairs = [("P106", "P31"), ("P19", "P625")]
guards = [("P21", "Q6581097"), ("P21", "Q6581072"), ("P1412", "Q1860"),
          ("P103", "Q1860"), ("P31", "Q43229")]
p = "http://www.wikidata.org/prop/direct/"
q = "http://www.wikidata.org/entity/"
cases = {b+"-"+g+"-"+o:(p+b,p+r,p+g,q+o) for b,r in pairs for g,o in guards}


if __name__ == "__main__":
    with Path("spec").open("x") as spec, Path("transfer.in").open("x") as requests:
        for name,(b,r,g,o) in cases.items():
            print(name,b,r,g,o,file=spec)
            text = (f"SELECT ?x1 (COUNT(*) AS ?n) WHERE {{ ?x1 <{b}> ?x2 . "
                    f"?x2 <{r}> ?x3 . ?x1 <{g}> <{o}> . }} GROUP BY ?x1")
            print("transfer/"+name,text,sep="\t",file=requests)
