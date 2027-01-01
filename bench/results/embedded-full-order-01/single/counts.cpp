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
    assert(shared.n+subject.n+object.n<UINT32_MAX);
    auto lookup=[&](const string& term, const Dict& tail)->Id {
        if(term.front()=='?') return 0;
        assert(term.front()=='<' && term.back()=='>');
        auto lexical=term.substr(1,term.size()-2);
        if(auto v=shared.find(lexical))return v;
        if(auto v=tail.find(lexical))return shared.n+v;
        return UINT32_MAX;
    };
    string endpoint;
    assert(cin>>endpoint);
    assert(!shared.find(endpoint) && !subject.find(endpoint) && !object.find(endpoint));
    cout<<"paths/446 absent_endpoint"<<endl;
    vector<uint64_t> result(281);
    struct Group {
        vector<unsigned> all, self;
        unordered_map<Id,vector<unsigned>> objects;
        bool empty()const{return all.empty() && self.empty() && objects.empty();}
    };
    vector<Group> groups(predicate.n+1);
    struct SubjectMatch {Id predicate,object;unsigned index;};
    unordered_map<Id,vector<SubjectMatch>> bound;
    for(unsigned n=1;n<=280;++n){
        unsigned index;
        string a,b,c;
        assert(cin>>index>>a>>b>>c);
        assert(index==n);
        Id u=lookup(a,subject),v=lookup(c,object);
        Id r=b.front()=='?'?0:predicate.find(b.substr(1,b.size()-2));
        if((!r && b.front()!='?') || u==UINT32_MAX || v==UINT32_MAX) continue;
        if(u) bound[u].push_back({r,v,n});
        else if(v) groups[r].objects[v].push_back(n);
        else if(a==c) groups[r].self.push_back(n);
        else groups[r].all.push_back(n);
    }
    assert((cin>>ws).eof());
    // Only a few fixed objects have an unbound predicate. A lossy
    // prefilter may skip a hash probe, never the exact comparison.
    vector<bool> possible(1<<16);
    for(auto& kv:groups[0].objects) possible[kv.first&65535]=true;
    assert(groups[0].self.empty() && groups[0].all.empty());
    auto add=[&](const Group& group,Id id){
        auto it=group.objects.find(id);
        if(it!=group.objects.end())for(auto n:it->second)++result[n];
    };
    uint64_t j=0;
    Id sid=1;
    auto it=bound.find(sid);
    for(uint64_t i=0;i<p.n;++i){
        Id pred=p.get(i);
        const auto& g=groups.at(pred);
        auto first=j;
        do {
            Id v=o.get(j);
            if(possible[v&65535])add(groups[0],v);
            if(!g.objects.empty())add(g,v);
            if(v==sid && sid<=shared.n)for(auto n:g.self)++result[n];
            if(it!=bound.end()){
                for(auto m:it->second)
                    if((!m.predicate || m.predicate==pred) && (!m.object || m.object==v))++result[m.index];
            }
        } while(!z.get(j++));
        for(auto n:g.all)result[n]+=j-first;
        if(y.get(i))it=bound.find(++sid);
    }
    assert(j==o.n && sid==shared.n+subject.n+1);
    for(unsigned n=1;n<=280;++n)cout<<"single_bgps/"<<n<<" "<<result[n]<<"\n";
}
