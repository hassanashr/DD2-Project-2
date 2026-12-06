// egraph_core.cpp -- C++ core for experiments/egraph_map.py
//
// Ports the two hot stages of the E-Graph mapper to C++:
//   1. matching the 9 library patterns against every e-class
//      (same DFS order as match_pattern_egraph / collect_egraph_matches), and
//   2. extraction: the Bellman-Ford area fixed point (extract_area_egraph) and the
//      Pareto (arrival, area) fixed point (extract_delay_egraph).
//
// Saturation and all rewrite rules stay in Python. The Python side passes the
// e-classes in its own iteration order, so ties are broken exactly as in the
// pure-Python version and the extracted netlists are identical.
//
// Plain C ABI (loaded with ctypes), standard library only. Build:
//   Linux/macOS: g++ -O2 -std=c++17 -shared -fPIC -o egraph_core.so egraph_core.cpp
//   Windows:     g++ -O2 -std=c++17 -shared -static -o egraph_core.dll egraph_core.cpp
//                (or: cl /O2 /EHsc /LD egraph_core.cpp /Fe:egraph_core.dll)
// or simply run: python experiments/build_core.py

#include <algorithm>
#include <cstdint>
#include <map>
#include <set>
#include <tuple>
#include <vector>

#if defined(_WIN32)
#define EGM_API extern "C" __declspec(dllexport)
#else
#define EGM_API extern "C" __attribute__((visibility("default")))
#endif

namespace {

typedef long long ll;
const ll INF = 1000000000000LL;  // 10**12, as in the Python code

enum { OP_VAR = 0, OP_CONST = 1, OP_INV = 2, OP_AND2 = 3 };
enum { PAT_VAR = 0, PAT_INV = 1, PAT_AND2 = 2 };
enum { CH_NONE = -3, CH_CONST = -2, CH_PI = -1 };  // choice kinds; >= 0 means a match index

struct PatNode {
    int kind;
    int var;    // for PAT_VAR: 0=a, 1=b, 2=c
    int c1, c2; // children (indices into Pattern::nodes)
};

struct Pattern {
    std::vector<PatNode> nodes;
    int root = -1;
};

struct Match {
    int cls;
    int cell;
    int npins;
    int pins[3];
};

struct Entry {  // one point of a Pareto frontier
    ll t, a;
    int kind;   // CH_PI, CH_CONST or a match index
    int nidx;
    int idx[3]; // chosen frontier index of each pin
};

struct Ctx {
    int n = 0;
    std::vector<int> off, op, ea, eb;  // e-nodes of each class, CSR, in Python's order
    std::vector<int> is_pi, pi_name, is_const, const_val;
    std::vector<ll> pi_arr;
    std::vector<int> cell_area, cell_delay, cell_arity;
    std::vector<Pattern> pats;
    std::vector<Match> matches;
    std::vector<int> moff;             // matches of class i: [moff[i], moff[i+1])
    // results
    std::vector<int> choice;           // area mode
    std::vector<ll> cost;
    std::vector<std::vector<Entry>> front;  // delay mode
    std::vector<int> nl_kind, nl_val, nl_nch;  // extracted netlist, preorder
    bool nl_error = false;
};

int parse_pattern(Pattern &p, const int *tok, int &pos) {
    int t = tok[pos++];
    PatNode node{0, -1, -1, -1};
    if (t >= 0) {
        node.kind = PAT_VAR;
        node.var = t;
    } else if (t == -1) {
        node.kind = PAT_INV;
        node.c1 = parse_pattern(p, tok, pos);
    } else {
        node.kind = PAT_AND2;
        node.c1 = parse_pattern(p, tok, pos);
        node.c2 = parse_pattern(p, tok, pos);
    }
    p.nodes.push_back(node);
    return (int)p.nodes.size() - 1;
}

// Continuation-passing version of the Python generator match_pattern_egraph:
// calls k(env) for every match, in the same order the generator yields them.
// The continuation is type-erased (Cont) so the recursion does not instantiate a
// new template per nesting level.
struct Cont {
    void *self;
    void (*fn)(void *, const int *);
    void operator()(const int *env) const { fn(self, env); }
};

template <class F>
Cont make_cont(F &f) {
    return Cont{(void *)&f, [](void *s, const int *env) { (*(F *)s)(env); }};
}

void match(const Ctx &c, const Pattern &p, int pn, int cid, const int *env, const Cont &k) {
    const PatNode &node = p.nodes[pn];
    if (node.kind == PAT_VAR) {
        int v = node.var;
        if (env[v] >= 0) {
            if (env[v] == cid && c.is_pi[cid]) k(env);
        } else {
            int env2[3] = {env[0], env[1], env[2]};
            env2[v] = cid;
            k((const int *)env2);
        }
        return;
    }
    if (node.kind == PAT_INV) {
        for (int e = c.off[cid]; e < c.off[cid + 1]; ++e)
            if (c.op[e] == OP_INV) match(c, p, node.c1, c.ea[e], env, k);
        return;
    }
    for (int e = c.off[cid]; e < c.off[cid + 1]; ++e) {
        if (c.op[e] != OP_AND2) continue;
        int l = c.ea[e], r = c.eb[e];
        int orders[2][2] = {{l, r}, {r, l}};
        int n_orders = (l != r) ? 2 : 1;
        for (int o = 0; o < n_orders; ++o) {
            int first = orders[o][0], second = orders[o][1];
            auto inner = [&](const int *env1) { match(c, p, node.c2, second, env1, k); };
            match(c, p, node.c1, first, env, make_cont(inner));
        }
    }
}

void collect_matches(Ctx &c) {
    c.matches.clear();
    c.moff.assign(c.n + 1, 0);
    for (int cid = 0; cid < c.n; ++cid) {
        c.moff[cid] = (int)c.matches.size();
        std::set<std::tuple<int, int, int, int>> seen;
        for (int cell = 0; cell < (int)c.pats.size(); ++cell) {
            const Pattern &p = c.pats[cell];
            int env0[3] = {-1, -1, -1};
            int ar = c.cell_arity[cell];
            auto on_match = [&](const int *env) {
                int p0 = env[0], p1 = ar >= 2 ? env[1] : -1, p2 = ar >= 3 ? env[2] : -1;
                auto key = std::make_tuple(cell, p0, p1, p2);
                if (seen.insert(key).second) {
                    Match m;
                    m.cls = cid;
                    m.cell = cell;
                    m.npins = ar;
                    m.pins[0] = p0;
                    m.pins[1] = p1;
                    m.pins[2] = p2;
                    c.matches.push_back(m);
                }
            };
            match(c, p, p.root, cid, env0, make_cont(on_match));
        }
    }
    c.moff[c.n] = (int)c.matches.size();
}

// ---------------------------------------------------------------- area mode

void emit_area(Ctx &c, int cid, int depth) {
    if (depth > 100000) { c.nl_error = true; return; }
    int ch = c.choice[cid];
    if (ch == CH_PI) {
        c.nl_kind.push_back(0); c.nl_val.push_back(c.pi_name[cid]); c.nl_nch.push_back(0);
    } else if (ch == CH_CONST) {
        c.nl_kind.push_back(1); c.nl_val.push_back(c.const_val[cid]); c.nl_nch.push_back(0);
    } else if (ch >= 0) {
        const Match &m = c.matches[ch];
        c.nl_kind.push_back(2); c.nl_val.push_back(m.cell); c.nl_nch.push_back(m.npins);
        for (int i = 0; i < m.npins; ++i) emit_area(c, m.pins[i], depth + 1);
    } else {
        c.nl_error = true;
    }
}

ll extract_area(Ctx &c, int root) {
    c.cost.assign(c.n, INF);
    c.choice.assign(c.n, CH_NONE);
    for (int i = 0; i < c.n; ++i)
        if (c.is_pi[i]) { c.cost[i] = 0; c.choice[i] = CH_PI; }
    for (int i = 0; i < c.n; ++i)
        if (c.is_const[i] && c.cost[i] > 0) { c.cost[i] = 0; c.choice[i] = CH_CONST; }

    for (int it = 0; it < c.n + 5; ++it) {
        bool changed = false;
        for (int cid = 0; cid < c.n; ++cid) {
            ll best_c = c.cost[cid];
            int best_ch = c.choice[cid];
            for (int mi = c.moff[cid]; mi < c.moff[cid + 1]; ++mi) {
                const Match &m = c.matches[mi];
                ll total = c.cell_area[m.cell];
                bool ok = true;
                for (int k = 0; k < m.npins; ++k) {
                    ll ic = c.cost[m.pins[k]];
                    if (ic >= INF) { ok = false; break; }
                    total += ic;
                }
                if (ok && total < best_c) { best_c = total; best_ch = mi; }
            }
            if (best_c < c.cost[cid]) {
                c.cost[cid] = best_c;
                c.choice[cid] = best_ch;
                changed = true;
            }
        }
        if (!changed) break;
    }
    c.nl_kind.clear(); c.nl_val.clear(); c.nl_nch.clear(); c.nl_error = false;
    emit_area(c, root, 0);
    return c.cost[root];
}

// --------------------------------------------------------------- delay mode

std::vector<Entry> prune_pareto(std::vector<Entry> entries) {
    std::stable_sort(entries.begin(), entries.end(), [](const Entry &x, const Entry &y) {
        return x.t != y.t ? x.t < y.t : x.a < y.a;
    });
    std::vector<Entry> frontier;
    ll min_area = INF;
    for (const Entry &e : entries) {
        if (e.a < min_area) {
            if (!frontier.empty() && frontier.back().t == e.t) frontier.back() = e;
            else frontier.push_back(e);
            min_area = e.a;
        }
    }
    return frontier;
}

struct Comb {
    ll t, a;
    int n;
    int idx[3];
};

void emit_delay(Ctx &c, int cid, int fidx, int depth) {
    if (depth > 100000 || fidx < 0 || fidx >= (int)c.front[cid].size()) { c.nl_error = true; return; }
    const Entry &e = c.front[cid][fidx];
    if (e.kind == CH_PI) {
        c.nl_kind.push_back(0); c.nl_val.push_back(c.pi_name[cid]); c.nl_nch.push_back(0);
    } else if (e.kind == CH_CONST) {
        c.nl_kind.push_back(1); c.nl_val.push_back(c.const_val[cid]); c.nl_nch.push_back(0);
    } else {
        const Match &m = c.matches[e.kind];
        c.nl_kind.push_back(2); c.nl_val.push_back(m.cell); c.nl_nch.push_back(m.npins);
        for (int k = 0; k < m.npins; ++k) emit_delay(c, m.pins[k], e.idx[k], depth + 1);
    }
}

void extract_delay(Ctx &c, int root, ll *out_t, ll *out_a) {
    c.front.assign(c.n, std::vector<Entry>());
    for (int i = 0; i < c.n; ++i)
        if (c.is_pi[i]) c.front[i].push_back(Entry{c.pi_arr[i], 0, CH_PI, 0, {0, 0, 0}});
    for (int i = 0; i < c.n; ++i)
        if (c.is_const[i]) c.front[i].push_back(Entry{0, 0, CH_CONST, 0, {0, 0, 0}});
    for (int i = 0; i < c.n; ++i)
        if (!c.front[i].empty()) c.front[i] = prune_pareto(c.front[i]);

    std::vector<Entry> cand;
    std::vector<Comb> comb, nxt_list;
    std::map<ll, Comb> nxt;
    for (int it = 0; it < c.n + 5; ++it) {
        bool changed = false;
        for (int cid = 0; cid < c.n; ++cid) {
            cand.assign(c.front[cid].begin(), c.front[cid].end());
            for (int mi = c.moff[cid]; mi < c.moff[cid + 1]; ++mi) {
                const Match &m = c.matches[mi];
                bool empty = false;
                for (int k = 0; k < m.npins; ++k)
                    if (c.front[m.pins[k]].empty()) { empty = true; break; }
                if (empty) continue;

                comb.assign(1, Comb{0, 0, 0, {0, 0, 0}});
                for (int k = 0; k < m.npins; ++k) {
                    const std::vector<Entry> &f = c.front[m.pins[k]];
                    nxt.clear();
                    for (const Comb &cur : comb) {
                        for (int j = 0; j < (int)f.size(); ++j) {
                            ll nt = cur.t >= f[j].t ? cur.t : f[j].t;
                            ll na = cur.a + f[j].a;
                            auto itn = nxt.find(nt);
                            if (itn == nxt.end() || na < itn->second.a) {
                                Comb nc = cur;
                                nc.t = nt;
                                nc.a = na;
                                nc.idx[nc.n] = j;
                                nc.n = cur.n + 1;
                                nxt[nt] = nc;
                            }
                        }
                    }
                    comb.clear();
                    ll min_a = INF;
                    for (auto &kv : nxt) {
                        if (kv.second.a < min_a) {
                            comb.push_back(kv.second);
                            min_a = kv.second.a;
                        }
                    }
                }
                ll d = c.cell_delay[m.cell], ar = c.cell_area[m.cell];
                for (const Comb &cb : comb) {
                    Entry e{cb.t + d, cb.a + ar, mi, cb.n, {cb.idx[0], cb.idx[1], cb.idx[2]}};
                    cand.push_back(e);
                }
            }
            std::vector<Entry> nf = prune_pareto(cand);
            const std::vector<Entry> &old = c.front[cid];
            bool same = nf.size() == old.size();
            for (size_t i = 0; same && i < nf.size(); ++i)
                if (nf[i].t != old[i].t || nf[i].a != old[i].a) same = false;
            if (!same) {
                c.front[cid] = std::move(nf);
                changed = true;
            }
        }
        if (!changed) break;
    }
    c.nl_kind.clear(); c.nl_val.clear(); c.nl_nch.clear(); c.nl_error = false;
    if (c.front[root].empty()) { c.nl_error = true; *out_t = -1; *out_a = -1; return; }
    *out_t = c.front[root][0].t;
    *out_a = c.front[root][0].a;
    emit_delay(c, root, 0, 0);
}

}  // namespace

// ------------------------------------------------------------------- C ABI

EGM_API int egm_version() { return 1; }

EGM_API void *egm_create(int n_classes, const int *enode_off, const int *enode_op,
                         const int *enode_a, const int *enode_b, const int *is_pi,
                         const ll *pi_arr, const int *pi_name, const int *is_const,
                         const int *const_val, int n_cells, const int *cell_area,
                         const int *cell_delay, const int *cell_arity, const int *pat_off,
                         const int *pat_tokens) {
    Ctx *c = new Ctx();
    c->n = n_classes;
    c->off.assign(enode_off, enode_off + n_classes + 1);
    int ne = c->off[n_classes];
    c->op.assign(enode_op, enode_op + ne);
    c->ea.assign(enode_a, enode_a + ne);
    c->eb.assign(enode_b, enode_b + ne);
    c->is_pi.assign(is_pi, is_pi + n_classes);
    c->pi_arr.assign(pi_arr, pi_arr + n_classes);
    c->pi_name.assign(pi_name, pi_name + n_classes);
    c->is_const.assign(is_const, is_const + n_classes);
    c->const_val.assign(const_val, const_val + n_classes);
    c->cell_area.assign(cell_area, cell_area + n_cells);
    c->cell_delay.assign(cell_delay, cell_delay + n_cells);
    c->cell_arity.assign(cell_arity, cell_arity + n_cells);
    for (int i = 0; i < n_cells; ++i) {
        Pattern p;
        int pos = pat_off[i];
        p.root = parse_pattern(p, pat_tokens, pos);
        c->pats.push_back(p);
    }
    collect_matches(*c);
    return c;
}

EGM_API int egm_num_matches(void *h) { return (int)((Ctx *)h)->matches.size(); }

EGM_API long long egm_extract_area(void *h, int root) { return extract_area(*(Ctx *)h, root); }

EGM_API void egm_extract_delay(void *h, int root, long long *out_t, long long *out_a) {
    extract_delay(*(Ctx *)h, root, out_t, out_a);
}

EGM_API int egm_netlist_size(void *h) {
    Ctx *c = (Ctx *)h;
    return c->nl_error ? -1 : (int)c->nl_kind.size();
}

EGM_API void egm_get_netlist(void *h, int *kind, int *val, int *nch) {
    Ctx *c = (Ctx *)h;
    std::copy(c->nl_kind.begin(), c->nl_kind.end(), kind);
    std::copy(c->nl_val.begin(), c->nl_val.end(), val);
    std::copy(c->nl_nch.begin(), c->nl_nch.end(), nch);
}

EGM_API void egm_destroy(void *h) { delete (Ctx *)h; }
