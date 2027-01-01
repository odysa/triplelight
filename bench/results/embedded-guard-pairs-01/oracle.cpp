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
    struct Pattern {
        unsigned key;
        Id bridge, guard, object;
    };
    vector<Pattern> patterns;
    vector<vector<Edge>> edges(predicate.n+1);
    vector<vector<size_t>> guards(predicate.n+1);
    vector<bool> need(predicate.n+1);
    vector<uint8_t> keep(shared.n+subject.n+1);
    assert(shared.n+subject.n+object.n<UINT32_MAX);
    unsigned key;
    string bridge,guard,constant;
    while(cin>>key>>bridge>>guard>>constant) {
        assert(patterns.size()<8);
        Id v=shared.find(constant);
        if(!v) {
            v=object.find(constant);
            assert(v);
            v+=shared.n;
        }
        Id b=predicate.find(bridge), g=predicate.find(guard);
        assert(b && g);
        need.at(b)=true;
        guards.at(g).push_back(patterns.size());
        patterns.push_back({key,b,g,v});
    }
    assert(cin.eof() && patterns.size()==3);
    uint64_t j=0;
    Id sid=1;
    for(uint64_t i=0;i<p.n;++i){
        auto pred=p.get(i);
        auto &out=edges.at(pred);
        const auto &filters=guards.at(pred);
        bool capture=need.at(pred);
        do {
            if(capture || !filters.empty()){
                Id v=o.get(j);
                if(capture) out.emplace_back(sid,v);
                for(auto k:filters) if(v==patterns[k].object) keep.at(sid)|=1u<<k;
            }
        } while(!z.get(j++));
        if(y.get(i)) ++sid;
    }
    assert(sid==keep.size() && j==o.n);
    for(size_t k=0;k<patterns.size();++k) {
        const auto &plan=patterns[k];
        ofstream out(to_string(plan.key)+".ref");
        uint64_t rows=0;
        for(auto [a,b]:edges.at(plan.bridge)) {
            if(!(keep.at(a)&(1u<<k))) continue;
            auto x=a<=shared.n?shared.decode(a):subject.decode(a-shared.n);
            auto y=b<=shared.n?shared.decode(b):object.decode(b-shared.n);
            assert(!x.empty() && !y.empty());
            out<<x<<'\t'<<y<<'\n';
            ++rows;
        }
        out.close();
        assert(out);
        cout<<plan.key<<" "<<rows<<endl;
    }
}
