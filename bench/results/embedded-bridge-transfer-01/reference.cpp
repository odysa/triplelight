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
    const auto subjects=shared.n+subject.n;
    assert(subjects+object.n<UINT32_MAX);
    // The fixed roster uses two bridges. Only shared IDs can link an
    // object to a subject, so keep right degrees in HDT shared ID order.
    struct Pattern { string name; Id bridge, right, guard, object; };
    vector<Pattern> specs;
    vector<vector<Id>> predicates(predicate.n+1);
    vector<vector<pair<Id, Id>>> edges(predicate.n+1);
    vector<vector<Id>> degrees(predicate.n+1);
    vector<bool> bridge(predicate.n+1);
    auto prop = [&](const string &iri) -> Id {
        auto id = predicate.find(iri);
        assert(id);
        return id;
    };
    string name,b,r,f,v;
    while(cin>>name>>b>>r>>f>>v) {
        assert(specs.size()<16 && name.find_first_not_of("0123456789PQ-")==string::npos);
        auto fixed=shared.find(v);
        if(!fixed) {
            fixed=object.find(v);
            assert(fixed);
            fixed+=shared.n;
        }
        bridge.at(prop(b))=true;
        predicates.at(prop(f)).push_back(specs.size());
        degrees.at(prop(r)).resize(shared.n+1);
        specs.push_back({name, prop(b), prop(r), prop(f), Id(fixed)});
    }
    assert(specs.size()==10);
    vector<uint16_t> matches(subjects+1);
    vector<size_t> sizes(specs.size());
    uint64_t sid=1,j=0;
    for(uint64_t i=0;i<p.n;++i) {
        auto pred=p.get(i);
        auto &degree=degrees.at(pred);
        const auto &filters=predicates.at(pred);
        do {
            if(!degree.empty() && sid<=shared.n) ++degree[sid];
            if(bridge[pred] || !filters.empty()) {
                auto target=o.get(j);
                if(bridge[pred] && target<=shared.n)
                    edges[pred].emplace_back(sid,target);
                for(auto k:filters) {
                    if(target==specs[k].object) {
                        matches[sid] |= 1u<<k;
                        ++sizes[k];
                    }
                }
            }
        } while(!z.get(j++));
        if(y.get(i)) ++sid;
    }
    assert(sid==subjects+1 && j==o.n);
    for(size_t k=0;k<specs.size();++k) {
        const auto &s=specs[k];
        const auto &list=edges[s.bridge];
        const auto &rhs=degrees[s.right];
        ofstream out(s.name+".ans",ios::binary);
        size_t count=0,total=0;
        for(size_t i=0;i<list.size();) {
            const Id key=list[i].first;
            uint64_t n=0;
            do { n+=rhs.at(list[i++].second); } while(i<list.size() && list[i].first==key);
            if(n && (matches.at(key)&(1u<<k))) {
                out.write(reinterpret_cast<const char *>(&key),sizeof key);
                out.write(reinterpret_cast<const char *>(&n),sizeof n);
                ++count;
                total+=n;
            }
        }
        out.close();
        assert(out);
        cout<<s.name<<'\t'<<sizes[k]<<'\t'<<count<<'\t'<<total<<endl;
    }
}
