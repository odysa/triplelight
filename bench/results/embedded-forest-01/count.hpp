#include "hdt.hpp"
#include <memory>
#include <map>
#include <set>
#include <array>
#ifdef NDEBUG
#error Assertions are required
#endif

using Id = uint32_t;
using Count = uint64_t;
using Relation = vector<pair<Id, Id>>;

Count product(Count a, Count b) {
    Count result;
    if (__builtin_mul_overflow(a,b,&result)) abort();
    return result;
}

void add(Count &a, Count b) {
    if (__builtin_add_overflow(a,b,&a)) abort();
}

// No pages denotes the unit function for an unconstrained leaf.
struct Weights {
    using Page = array<Count,4096>;
    vector<unique_ptr<Page>> pages;
    Count get(Id i) const {
        if (pages.empty()) return 1;
        auto &p = pages.at(i/4096);
        return p ? (*p)[i%4096] : 0;
    }
    void increment(Id i, Count n) {
        auto &p = pages.at(i/4096);
        if (!p) p = make_unique<Page>();
        add((*p)[i%4096],n);
    }
};

struct Arm {
    const Relation *edges;
    bool reverse;
    string child;
    Id constant;
};

struct Query {
    string key, digest;
    size_t atoms, width, components;
    map<string,vector<Arm>> graph;
    set<string> visited;
    size_t pages;
    Count total;
    Count centers=0;

    // One incoming message per child. Sum out the child, multiply
    // independent arms at the same parent, reduce the root directly.
    Weights fold(string node, string parent) {
        assert(visited.insert(node).second);
        auto arms = graph.at(node);
        erase_if(arms,[&](auto &a){return !parent.empty() && a.child==parent;});
        stable_sort(arms.begin(),arms.end(),[](auto &a,auto &b){
            if (a.child.empty()!=b.child.empty()) return a.child.empty();
            return a.edges->size()<b.edges->size();
        });
        Weights current;
        for (auto &a : arms) {
            bool root_sum = parent.empty() && &a==&arms.back();
            Weights next, child;
            vector<bool> support;
            if (root_sum && arms.size()==atoms) support.resize(pages*4096);
            if (!root_sum) next.pages.resize(pages);
            if (!a.child.empty()) child = fold(a.child,node);
            for (auto [s,o] : *a.edges) {
                Id i = a.reverse ? o : s, j = a.reverse ? s : o;
                if (a.child.empty() && j!=a.constant) continue;
                auto prior = current.get(i);
                if (!prior) continue;
                auto n = product(prior,child.get(j));
                if (!support.empty() && n && !support[i]) {
                    support[i]=true;
                    centers++;
                }
                if (root_sum) add(total,n);
                else if (n) next.increment(i,n);
            }
            current = std::move(next);
        }
        return current;
    }

    Count count() {
        assert(width==graph.size());
        size_t binary = 0;
        for (auto &[_,arms] : graph)
            for (auto &a : arms) binary += !a.child.empty();
        if (binary/2+components!=width) {
            assert(atoms==2 && binary==4 && width==2 && components==1);
            auto &arms = graph.begin()->second;
            assert(arms.size()==2 && arms[0].reverse!=arms[1].reverse &&
                   arms[0].edges==arms[1].edges);
            auto &edges = *arms[0].edges;
            Count n=0;
            for (auto [s,o] : edges)
                n+=binary_search(edges.begin(),edges.end(),pair{o,s});
            return n;
        }
        Count result=1;
        for (size_t i=0;i<components;i++) {
            string root;
            for (auto &[v,arms] : graph)
                if (!visited.contains(v) && (root.empty() || arms.size()>graph.at(root).size()))
                    root=v;
            assert(!root.empty());
            total=0;
            fold(root,"");
            result=product(result,total);
        }
        assert(visited.size()==width);
        return result;
    }
};
