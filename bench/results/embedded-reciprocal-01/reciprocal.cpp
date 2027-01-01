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
    string property;
    assert(cin>>property);
    auto target=predicate.find(property);
    assert(target);
    vector<pair<Id,Id>> edges;
    uint64_t j=0;
    Id sid=1;
    for(uint64_t i=0;i<p.n;++i){
        auto pred=p.get(i);
        do {
            if(pred==target && sid<=shared.n){
                Id v=o.get(j);
                if(v<=shared.n)edges.emplace_back(sid,v);
            }
        } while(!z.get(j++));
        if(y.get(i)) ++sid;
    }
    assert(sid==shared.n+subject.n+1 && j==o.n && is_sorted(edges.begin(),edges.end()));
    vector<pair<string,string>> matched;
    for(auto [a,b]:edges) if(binary_search(edges.begin(),edges.end(),make_pair(b,a)))
        matched.emplace_back(shared.decode(a),shared.decode(b));
    sort(matched.begin(),matched.end());
    cerr<<"shared-edges "<<edges.size()<<" matches "<<matched.size()<<endl;
    for(auto &[a,b]:matched)cout<<"<"<<a<<">\t<"<<b<<">\n";
}
