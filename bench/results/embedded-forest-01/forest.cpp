#include "count.hpp"
string iri(string token) {
    assert(token.starts_with("<") && token.ends_with(">"));
    return token.substr(1,token.size()-2);
}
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
    auto universe=shared.n+subject.n+object.n;
    assert(universe<UINT32_MAX);
    auto resolve=[&](string term,bool obj)->Id {
        auto name=iri(term);
        if (auto id=shared.find(name)) return id;
        auto id=(obj?object:subject).find(name);
        return id ? id+shared.n+(obj?subject.n:0) : 0;
    };
    vector<unique_ptr<Relation>> tables(predicate.n+1);
    vector<Query> queries;
    string key,state;
    while (cin>>key) {
        auto &q=queries.emplace_back();
        q.key=key;
        q.pages=universe/4096+1;
        assert(cin>>q.atoms>>q.width>>q.components>>state>>q.digest);
        for (size_t i=0;i<q.atoms;i++) {
            string a,b,prop;
            assert(cin>>a>>prop>>b);
            auto &edges=tables.at(predicate.find(iri(prop)));
            if (!edges) edges=make_unique<Relation>();
            assert(a!=b && (a[0]=='?' || b[0]=='?'));
            for (bool reverse : {false,true}) {
                if (a[0]=='?') {
                    bool variable=b[0]=='?';
                    q.graph[a].push_back({edges.get(),reverse,variable?b:"",
                                          variable?0:resolve(b,!reverse)});
                }
                swap(a,b);
            }
        }
    }
    assert(cin.eof() && queries.size()==240);
    Id sid=1;
    uint64_t j=0;
    for (uint64_t i=0;i<p.n;i++) {
        auto &edges=tables.at(p.get(i));
        do {
            if (edges) {
                auto id=o.get(j);
                edges->emplace_back(sid,id>shared.n?id+subject.n:id);
            }
        } while (!z.get(j++));
        sid+=y.get(i);
    }
    assert(j==o.n && sid==shared.n+subject.n+1);
    for (auto &edges : tables)
        if (edges) assert(adjacent_find(edges->begin(),edges->end(),greater_equal<>())==edges->end());
    cout<<"key\tatoms\twidth\tcomponents\tquery_sha256\trows\tcenters\n";
    for (auto &q : queries)
        cout<<q.key<<'\t'<<q.atoms<<'\t'<<q.width<<'\t'<<q.components<<'\t'
            <<q.digest<<'\t'<<q.count()<<'\t'<<q.centers<<endl;
}
