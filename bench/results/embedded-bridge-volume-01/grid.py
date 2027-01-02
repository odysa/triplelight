from itertools import product

for a, b, t, r in product((1082, 625), (17, 131), (6256, 35657), (36, 150)):
    p = "http://www.wikidata.org/prop/direct/P"
    q = "http://www.wikidata.org/entity/Q"
    print(
        f"grid/{a}-{b}-{t}-{r}\tSELECT * WHERE {{ ?x1 <{p}{a}> ?x2 . ?x1 <{p}{b}> ?x3 . ?x3 <{p}31> <{q}{t}> . ?x3 <{p}{r}> ?x4 . }}"
    )
