#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <unordered_map>
#include <vector>
using namespace std;
#ifdef NDEBUG
#error Assertions required
#endif
using Row=array<uint32_t,4>;
int main(){
    static_assert(endian::native==endian::little && sizeof(Row)==16);
    unordered_map<uint64_t,uint32_t> ids[2];
    for(int i=0;i<2;++i){
        unordered_map<string,uint32_t> terms;
        ifstream f(i==0?"subjects":"objects");
        string s;
        while(getline(f,s)){
            auto k=s.find('\t');
            assert(k!=string::npos);
            auto value=s.substr(k+1);
            if(value.starts_with("http://")) value="<"+value+">";
            else assert(value.starts_with("\"") || value.starts_with("_:"));
            assert(terms.emplace(value,stoul(s.substr(0,k))).second);
        }
        assert(f.eof());
        ifstream engine("168.map");
        while(getline(engine,s)) {
            auto k=s.find('\t');
            assert(k!=string::npos);
            auto value=s.substr(k+1);
            auto it=terms.find(value);
            if(it!=terms.end()) {
                assert(ids[i].emplace(stoull(s.substr(0,k)),it->second).second);
            }
        }
        assert(engine.eof());
    }
    ifstream a("168.ref",ios::binary), b("168.rows",ios::binary);
    vector<Row> x,y;
    x.reserve(16893224);
    y.reserve(16893224);
    Row v;
    uint64_t u[4];
    while(a.read(reinterpret_cast<char*>(&v),sizeof v))x.push_back(v);
    while(b.read(reinterpret_cast<char*>(u),sizeof u)){
        for(int i=0;i<4;++i){
            auto &dict=ids[i!=0];
            if(!dict.contains(u[i])){ cerr<<"unmatched "<<i<<" "<<u[i]<<endl; return 1; }
            v[i]=dict.at(u[i]);
        }
        y.push_back(v);
    }
    assert(a.eof() && b.eof() && !a.gcount() && !b.gcount());
    assert(x.size()==16893224 && x.size()==y.size());
    sort(x.begin(),x.end());
    sort(y.begin(),y.end());
    if(x!=y){cerr<<"168 binding mismatch"<<endl;return 2;}
    cout<<"168 equal "<<x.size()<<endl;
}
