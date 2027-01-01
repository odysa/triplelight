#include "hdt.hpp"
int main(int argc,char**argv){
    assert(argc==2);
    int fd=open(argv[1],O_RDONLY);
    auto size=lseek(fd,0,SEEK_END);
    auto base=static_cast<Byte>(mmap(nullptr,size,PROT_READ,MAP_PRIVATE,fd,0));
    assert(base!=MAP_FAILED);
    Byte pos=base;
    control(pos,1);auto h=control(pos,2);assert(h=="length=1683;");pos+=1683;
    control(pos,3);
    Dict shared(pos),subject(pos),predicate(pos),object(pos);
    assert(control(pos,4).find("order=1;")!=string::npos);
    Packed y(pos,true),z(pos,true),p(pos),o(pos);
    assert(pos==base+size&&p.n==y.n&&o.n==z.n&&o.n==1253567798);
    using Id=uint32_t;
    using Edge = pair<Id,Id>;
    vector<Edge> arcs[2], leaves[2];
    const string iri="http://www.wikidata.org/prop/direct/P";
    const Id bridge[]={Id(predicate.find(iri+"106")),Id(predicate.find(iri+"19"))};
    const Id rhs[]={Id(predicate.find(iri+"31")),Id(predicate.find(iri+"625"))};
    const Id human=shared.find("http://www.wikidata.org/entity/Q5");
    assert(bridge[0] && bridge[1] && rhs[0] && rhs[1] && human);
    vector<bool> keep(shared.n+subject.n+1);
    uint64_t j=0;
    Id s=1;
    for(uint64_t i=0;i<p.n;++i) {
        auto pred=p.get(i);
        do {
            if(pred==bridge[0] || pred==bridge[1] || pred==rhs[0] || pred==rhs[1]) {
                Id v=o.get(j);
                if(pred==rhs[0] && v==human) keep.at(s)=true;
                for(int k=0;k<2;++k) {
                    if(pred==bridge[k] && v<=shared.n) arcs[k].emplace_back(s,v);
                    if(pred==rhs[k] && s<=shared.n) leaves[k].emplace_back(s,v);
                }
            }
        } while(!z.get(j++));
        if(y.get(i)) ++s;
    }
    assert(j==o.n && s==keep.size());
    for(int k=0;k<2;++k) {
        auto& list=leaves[k];
        assert(is_sorted(list.begin(),list.end()));
        ofstream out(k?"435.ref":"151.ref");
        uint64_t rows=0;
        for(auto [a,b]:arcs[k]) if(keep[a]) {
            auto it=lower_bound(list.begin(),list.end(),Edge(b,0));
            if(it==list.end() || it->first!=b) continue;
            string first=a<=shared.n?shared.decode(a):subject.decode(a-shared.n);
            string second=shared.decode(b);
            while(it!=list.end() && it->first==b) {
                auto c=it++->second;
                string last=c<=shared.n?shared.decode(c):object.decode(c-shared.n);
                assert(last.find_first_of("\t\n\r")==string::npos);
                out<<first<<'\t'<<second<<'\t'<<last<<'\n';
                ++rows;
            }
        }
        out.close();assert(out);
        cout<<k<<" "<<rows<<endl;
    }
}
