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
        Id bridge, leaf, guard, object;
        string columns;
    };
    vector<Pattern> patterns;
    vector<vector<Edge>> edges(predicate.n+1);
    vector<vector<size_t>> guards(predicate.n+1);
    vector<bool> need(predicate.n+1);
    vector<uint8_t> keep(shared.n+subject.n+1);
    assert(shared.n+subject.n+object.n<UINT32_MAX);
    unsigned key;
    string bridge,leaf,guard,constant,columns;
    while(cin>>key>>bridge>>leaf>>guard>>constant>>columns) {
        assert(patterns.size()<8);
        auto k=columns;
        sort(k.begin(),k.end());
        assert(k=="123");
        Id v=shared.find(constant);
        if(!v) {
            v=object.find(constant);
            assert(v);
            v+=shared.n;
        }
        Id b=predicate.find(bridge), r=predicate.find(leaf), g=predicate.find(guard);
        assert(b && r && g);
        need.at(b)=need.at(r)=true;
        guards.at(g).push_back(patterns.size());
        patterns.push_back({key,b,r,g,v,columns});
    }
    assert(cin.eof() && patterns.size()==8);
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
        const auto &rhs=edges.at(plan.leaf);
        assert(is_sorted(rhs.begin(),rhs.end()));
        ofstream out(to_string(plan.key)+".ref");
        uint64_t rows=0;
        for(auto [a,b]:edges.at(plan.bridge)) {
            if(!(keep.at(a)&(1u<<k)) || b>shared.n) continue;
            auto it=lower_bound(rhs.begin(),rhs.end(),Edge(b,0));
            if(it==rhs.end() || it->first!=b) continue;
            string row[3];
            auto &order=plan.columns;
            row[order[0]-'1']=a<=shared.n?shared.decode(a):subject.decode(a-shared.n);
            row[order[1]-'1']=shared.decode(b);
            while(it!=rhs.end() && it->first==b){
                auto c=it++->second;
                row[order[2]-'1']=c<=shared.n?shared.decode(c):object.decode(c-shared.n);
                for(auto &field:row) assert(!field.empty() && field.find_first_of("\t\n\r")==string::npos);
                out<<row[0]<<'\t'<<row[1]<<'\t'<<row[2]<<'\n';
                ++rows;
            }
        }
        out.close();
        assert(out);
        cout<<plan.key<<" "<<rows<<endl;
    }
}
