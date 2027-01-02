from itertools import product
for a,b,t,r in product((570,2048),(27,495),(6256,35657),(30,)):
    p='http://www.wikidata.org/prop/direct/P'
    q='http://www.wikidata.org/entity/Q'
    print(f"transfer/{a}-{b}-{t}-{r}\tSELECT * WHERE {{ ?x1 <{p}{a}> ?x2 . ?x1 <{p}{b}> ?x3 . ?x3 <{p}31> <{q}{t}> . ?x3 <{p}{r}> ?x4 . }}")
