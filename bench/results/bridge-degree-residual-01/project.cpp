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
    struct Arm { Id prop; bool incoming; Id fixed; };
    struct Tree { string key; Id prop; vector<Arm> arms[2]; };
    vector<Tree> trees;
    vector<vector<pair<Id,Id>>> rel(predicate.n+1);
    vector<bool> keep(predicate.n+1);
    auto pred=[&](string iri) -> Id {
        auto id=predicate.find(iri); assert(id);
        keep.at(id)=true;
        return id;
    };
    string k,b;
    while(cin>>k>>b) {
        Tree t{k,pred(b),{}};
        for(auto& side:t.arms) {
            int n; cin>>n; assert(n>0);
            for(int i=0;i<n;++i) {
                string prop,value; bool rev;
                cin>>prop>>rev>>value;
                uint64_t id=0;
                if(value!="-") {
                    id=shared.find(value);
                    if(!id){
                        id=rev?subject.find(value):object.find(value);
                        assert(id); id+=rev?shared.n:subjects;
                    }
                }
                side.push_back({pred(prop),rev,Id(id)});
            }
        }
        trees.push_back(t);
    }
    assert(trees.size()==3);
    uint64_t sid=1,j=0;
    for(uint64_t g=0;g<p.n;++g) {
        const auto pi=p.get(g);
        do {
            if(keep.at(pi)) {
                auto oid=o.get(j);
                if(oid>shared.n)oid+=subject.n;
                rel[pi].emplace_back(sid,oid);
            }
        } while(!z.get(j++));
        if(y.get(g))++sid;
    }
    assert(j==o.n&&sid==subjects+1);

    // Split base adjacency from the right-hand measure and from
    // all three outer inputs. Never use a left filter to build a measure.
    auto write=[](ofstream& stream,Id x){
        stream.write(reinterpret_cast<const char*>(&x),sizeof x);
    };
    for (auto& t: trees) {
        auto name=t.key.substr(t.key.find('/')+1);
        assert(t.arms[0].size()==1&&t.arms[1].size()==1);
        const auto left=t.arms[0][0],right=t.arms[1][0];
        assert(!left.incoming&&!right.incoming&&!right.fixed);
        const auto& edges=rel[t.prop];
        ofstream out(name+".bin",ios::binary);
        for(auto arm:{left,right}) {
            auto& pairs=rel[arm.prop];
            size_t count=0;
            for(size_t i=0;i<pairs.size();) {
                auto x=pairs[i].first;
                Id n=0;
                do{n+=(!arm.fixed||arm.fixed==pairs[i].second);++i;}
                while(i<pairs.size()&&pairs[i].first==x);
                if(n){write(out,x);write(out,n);++count;}
            }
            write(out,0);cerr<<name<<" support "<<count<<endl;
        }
        for(size_t i=0;i<edges.size();) {
            auto x=edges[i].first;
            size_t k=i;
            do{++i;}while(i<edges.size()&&edges[i].first==x);
            write(out,x);write(out,Id(i-k));
            for(size_t r=k;r<i;++r)write(out,edges[r].second);
        }
        out.close();assert(out);
        cerr<<name<<" edges "<<edges.size()<<endl;
    }
}
