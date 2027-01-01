#include "hdt.hpp"
#include <fstream>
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
    vector<vector<pair<Id,Id>>> edges(predicate.n+1);
    vector<unsigned> wanted(predicate.n+1);
    for(unsigned n:{17,22,26,131,150,279,3373}){
        auto id=predicate.find("http://www.wikidata.org/prop/direct/P"+to_string(n));
        assert(id);
        wanted[id]=n;
    }
    uint64_t j=0;
    Id sid=1;
    for(uint64_t i=0;i<p.n;++i){
        auto pred=p.get(i);
        do {
            if(wanted[pred] && sid<=shared.n){
                Id v=o.get(j);
                if(v<=shared.n)edges.at(pred).emplace_back(sid,v);
            }
        } while(!z.get(j++));
        if(y.get(i)) ++sid;
    }
    assert(sid==shared.n+subject.n+1 && j==o.n);
    for(size_t i=0;i<wanted.size();++i)if(wanted[i]){
        const auto &e=edges[i];
        assert(is_sorted(e.begin(),e.end()));
        uint64_t n=0,loops=0;
        ofstream out(to_string(wanted[i])+".ref");
        for(auto [a,b]:e)if(binary_search(e.begin(),e.end(),make_pair(b,a))){
            ++n;
            out<<"<"<<shared.decode(a)<<">\t<"<<shared.decode(b)<<">\n";
            loops+=a==b;
        }
        cout<<"derived/"<<wanted[i]<<" "<<e.size()<<" "<<n<<" "<<loops<<endl;
    }
}
