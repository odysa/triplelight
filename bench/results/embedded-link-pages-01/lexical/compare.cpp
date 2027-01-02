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
using Row=array<uint32_t,3>;
int main(){
    static_assert(endian::native==endian::little && sizeof(Row)==12);
    unordered_map<string,uint32_t> terms[3];
    int i=0;
    for(string name:{"people","places","words"}){
        ifstream f(name);
        string s;
        while(getline(f,s)){
            auto k=s.find('\t');
            assert(k!=string::npos);
            auto value=s.substr(k+1);
            if(value.starts_with("http://"))value="<"+value+">";
            else assert(value.starts_with("\""));
            assert(terms[i].emplace(value,stoul(s.substr(0,k))).second);
        }
        assert(f.eof());
        ++i;
    }
    for(string q:{"137","138"}){
        unordered_map<uint64_t,uint32_t> ids[3];
        ifstream f(q+".map");
        string s;
        while(getline(f,s)){
            auto k=s.find('\t');
            assert(k!=string::npos);
            auto value=s.substr(k+1);
            bool found=false;
            for(int j=0;j<3;++j)if(auto it=terms[j].find(value);it!=terms[j].end()){
                assert(ids[j].emplace(stoull(s.substr(0,k)),it->second).second);
                found=true;
            }
            if(!found){cerr<<"unmatched "<<value<<endl;return 1;}
        }
        assert(f.eof());
        ifstream a(q+".ref",ios::binary), b(q+".rows",ios::binary);
        vector<Row> x,y;
        Row v;
        uint64_t u[3];
        while(a.read(reinterpret_cast<char*>(&v),sizeof v))x.push_back(v);
        while(b.read(reinterpret_cast<char*>(u),sizeof u))y.push_back({ids[0].at(u[0]),ids[1].at(u[1]),ids[2].at(u[2])});
        assert(a.eof() && b.eof() && !a.gcount() && !b.gcount());
        assert(x.size()==(q=="137"?9468982:11966170) && x.size()==y.size());
        sort(x.begin(),x.end());
        sort(y.begin(),y.end());
        if (x != y) { cerr << q << " binding mismatch" << endl; return 2; }
        cout<<q<<" equal "<<x.size()<<endl;
    }
}
