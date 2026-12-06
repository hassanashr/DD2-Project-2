import functools
import heapq
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cover.library import LIBRARY
from cover.parser import postorder


class EGraph:
    def __init__(self):
        self.parent = []
        self.classes = {}
        self.hashcons = {}
        self.worklist = []
        self._n_enodes = 0  # running e-node count, so num_enodes() is O(1)

    def find(self, cid):
        while self.parent[cid] != cid:
            self.parent[cid] = self.parent[self.parent[cid]]
            cid = self.parent[cid]
        return cid

    def canonical(self, enode):
        op = enode[0]
        if op == "VAR" or op == "CONST":
            return enode
        if op == "INV":
            return ("INV", self.find(enode[1]))
        if op == "AND2":
            a = self.find(enode[1])
            b = self.find(enode[2])
            if a <= b:
                return ("AND2", a, b)
            return ("AND2", b, a)
        return enode

    def add(self, enode):
        canon = self.canonical(enode)
        if canon in self.hashcons:
            return self.find(self.hashcons[canon])
        cid = len(self.parent)
        self.parent.append(cid)
        self.classes[cid] = {canon}
        self.hashcons[canon] = cid
        self._n_enodes += 1
        return cid

    def union(self, a, b):
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return ra
        if len(self.classes[ra]) < len(self.classes[rb]):
            ra, rb = rb, ra
        self.parent[rb] = ra
        before = len(self.classes[ra]) + len(self.classes[rb])
        self.classes[ra].update(self.classes[rb])
        del self.classes[rb]
        self._n_enodes += len(self.classes[ra]) - before
        self.worklist.append(ra)
        return ra

    def rebuild(self):
        while self.worklist:
            self.worklist.clear()
            new_hashcons = {}
            merges = []
            for cid in list(self.classes.keys()):
                if self.find(cid) != cid:
                    continue
                new_nodes = set()
                for enode in self.classes[cid]:
                    canon = self.canonical(enode)
                    new_nodes.add(canon)
                    if canon in new_hashcons:
                        other = self.find(new_hashcons[canon])
                        if other != cid:
                            merges.append((cid, other))
                    else:
                        new_hashcons[canon] = cid
                self.classes[cid] = new_nodes
            self.hashcons = new_hashcons
            for a, b in merges:
                self.union(a, b)
        # rebuild de-duplicates class contents, so recount once here (O(n) per rebuild)
        self._n_enodes = sum(len(nodes) for nodes in self.classes.values())

    def num_enodes(self):
        return self._n_enodes

    def num_classes(self):
        return len(self.classes)


def build_egraph_from_tree(tree):
    eg = EGraph()
    node_to_class = {}
    for pi in sorted(tree["inputs"]):
        node_to_class[pi] = eg.add(("VAR", pi))
    nodes = tree["nodes"]
    for name in postorder(tree):
        op, fanins = nodes[name]
        if op == "INV":
            cid = eg.add(("INV", node_to_class[fanins[0]]))
        else:
            cid = eg.add(("AND2", node_to_class[fanins[0]], node_to_class[fanins[1]]))
        node_to_class[name] = cid
    root_cid = eg.find(node_to_class[tree["root"]])
    return eg, root_cid


def add_balanced_and_choices(eg, tree, arrivals):
    """For every maximal associative AND2 cluster in the subject tree, insert
    both a min-depth balanced tree and an arrival-aware Huffman-balanced tree
    into the cluster root's e-class."""
    nodes = tree["nodes"]
    est_arr = {}
    node_cid = {}
    for pi in sorted(tree["inputs"]):
        est_arr[pi] = arrivals.get(pi, 0)
        node_cid[pi] = eg.add(("VAR", pi))

    for name in postorder(tree):
        op, fanins = nodes[name]
        if op == "INV":
            c = node_cid[fanins[0]]
            node_cid[name] = eg.add(("INV", c))
            est_arr[name] = est_arr[fanins[0]] + 1
        else:
            c0 = node_cid[fanins[0]]
            c1 = node_cid[fanins[1]]
            node_cid[name] = eg.add(("AND2", c0, c1))
            est_arr[name] = max(est_arr[fanins[0]], est_arr[fanins[1]]) + 2

    parent_op = {}
    for name, (op, fanins) in nodes.items():
        for child in fanins:
            parent_op[child] = op

    def collect_and_leaves(sig):
        if sig in nodes and nodes[sig][0] == "AND2":
            left, right = nodes[sig][1]
            return collect_and_leaves(left) + collect_and_leaves(right)
        return [sig]

    for name, (op, fanins) in nodes.items():
        if op != "AND2":
            continue
        if parent_op.get(name) == "AND2":
            continue
        leaves = collect_and_leaves(name)
        if len(leaves) < 3:
            continue

        target_cid = eg.find(node_cid[name])

        # 1) Arrival-aware Huffman tree (earliest two combined first, push late to root)
        heap = []
        tie = 0
        for lf in leaves:
            heapq.heappush(heap, (est_arr[lf], tie, eg.find(node_cid[lf])))
            tie += 1
        while len(heap) > 1:
            t1, _, c1 = heapq.heappop(heap)
            t2, _, c2 = heapq.heappop(heap)
            merged = eg.add(("AND2", c1, c2))
            heapq.heappush(heap, (max(t1, t2) + 2, tie, merged))
            tie += 1
        eg.union(target_cid, heap[0][2])

        # 2) Balanced min-depth binary tree (good for area & equal-arrival delay)
        layer = [eg.find(node_cid[lf]) for lf in leaves]
        while len(layer) > 1:
            nxt = []
            i = 0
            while i < len(layer):
                if i + 1 < len(layer):
                    nxt.append(eg.add(("AND2", layer[i], layer[i + 1])))
                    i += 2
                else:
                    nxt.append(layer[i])
                    i += 1
            layer = nxt
        eg.union(target_cid, layer[0])

    eg.rebuild()


def saturate(eg, max_iters=4, max_enodes=800):
    """Run bounded equality saturation with sound Boolean algebraic rules."""
    for _ in range(max_iters):
        merges = []
        snapshot = {cid: list(nodes) for cid, nodes in eg.classes.items()}

        # Index INV and AND2 lookup maps for fast pattern matching on the snapshot
        invs = {}
        ands = {}
        consts = {}
        for cid, nodes in snapshot.items():
            for enode in nodes:
                op = enode[0]
                if op == "INV":
                    invs.setdefault(cid, []).append(enode[1])
                elif op == "AND2":
                    ands.setdefault(cid, []).append((enode[1], enode[2]))
                elif op == "CONST":
                    consts[cid] = enode[1]

        def budget_ok():
            return eg.num_enodes() < max_enodes

        for cid, nodes in snapshot.items():
            for enode in nodes:
                op = enode[0]

                if op == "INV":
                    x = enode[1]
                    # Double negation: INV(INV(u)) -> u
                    for u in invs.get(x, []):
                        merges.append((cid, u))
                    # Constant folding: INV(0) -> 1, INV(1) -> 0
                    if x in consts:
                        merges.append((cid, eg.add(("CONST", 1 - consts[x]))))

                    # Factoring Rule 1: INV(AND2(INV(AND2(x,y)), INV(AND2(x,z))))
                    # == xy + xz == x(y + z) == AND2(x, INV(AND2(INV(y), INV(z))))
                    if budget_ok():
                        for a_cid, b_cid in ands.get(x, []):
                            for a_in in invs.get(a_cid, []):
                                for b_in in invs.get(b_cid, []):
                                    for x1, y1 in ands.get(a_in, []):
                                        for x2, y2 in ands.get(b_in, []):
                                            shared = None
                                            if x1 == x2:
                                                shared, o1, o2 = x1, y1, y2
                                            elif x1 == y2:
                                                shared, o1, o2 = x1, y1, x2
                                            elif y1 == x2:
                                                shared, o1, o2 = y1, x1, y2
                                            elif y1 == y2:
                                                shared, o1, o2 = y1, x1, x2
                                            if shared is not None and budget_ok():
                                                no1 = eg.add(("INV", o1))
                                                no2 = eg.add(("INV", o2))
                                                or_node = eg.add(("INV", eg.add(("AND2", no1, no2))))
                                                rhs = eg.add(("AND2", shared, or_node))
                                                merges.append((cid, rhs))

                elif op == "AND2":
                    a, b = enode[1], enode[2]

                    # Idempotence: AND2(a, a) -> a
                    if a == b:
                        merges.append((cid, a))

                    # Complement: AND2(a, INV(a)) -> CONST(0)
                    if a in invs.get(b, []) or b in invs.get(a, []):
                        merges.append((cid, eg.add(("CONST", 0))))

                    # Constant folding
                    if a in consts:
                        if consts[a] == 0:
                            merges.append((cid, eg.add(("CONST", 0))))
                        else:
                            merges.append((cid, b))
                    if b in consts:
                        if consts[b] == 0:
                            merges.append((cid, eg.add(("CONST", 0))))
                        else:
                            merges.append((cid, a))

                    # Absorption: AND2(x, INV(AND2(x, y))) -> AND2(x, INV(y))
                    # and AND2(INV(x), INV(AND2(x, y))) -> INV(x)
                    for left, right in ((a, b), (b, a)):
                        for inner in invs.get(right, []):
                            for u, v in ands.get(inner, []):
                                if left == u and budget_ok():
                                    merges.append((cid, eg.add(("AND2", left, eg.add(("INV", v))))))
                                elif left == v and budget_ok():
                                    merges.append((cid, eg.add(("AND2", left, eg.add(("INV", u))))))
                                if u in invs.get(left, []) or v in invs.get(left, []):
                                    merges.append((cid, left))

                    # Associativity: AND2(AND2(x, y), z) -> AND2(x, AND2(y, z)), AND2(y, AND2(x, z))
                    if budget_ok():
                        for left, right in ((a, b), (b, a)):
                            for x, y in ands.get(left, []):
                                if not budget_ok():
                                    break
                                if x != y:
                                    r1 = eg.add(("AND2", x, eg.add(("AND2", y, right))))
                                    r2 = eg.add(("AND2", y, eg.add(("AND2", x, right))))
                                    merges.append((cid, r1))
                                    merges.append((cid, r2))

                    # XOR alternative factoring:
                    # AND2(INV(AND2(INV(p), INV(q))), INV(AND2(p, q)))
                    # <-> INV(AND2(INV(AND2(p, INV(q))), INV(AND2(INV(p), q))))
                    if budget_ok():
                        for or_side, nand_side in ((a, b), (b, a)):
                            for nor_in in invs.get(or_side, []):
                                for np, nq in ands.get(nor_in, []):
                                    p_list = invs.get(np, [])
                                    q_list = invs.get(nq, [])
                                    if not p_list or not q_list:
                                        continue
                                    for ab_in in invs.get(nand_side, []):
                                        for u, v in ands.get(ab_in, []):
                                            if (u in p_list and v in q_list) or (v in p_list and u in q_list):
                                                if not budget_ok():
                                                    break
                                                p = u if u in p_list else v
                                                q = v if u in p_list else u
                                                n_p = eg.add(("INV", p))
                                                n_q = eg.add(("INV", q))
                                                t1 = eg.add(("INV", eg.add(("AND2", p, n_q))))
                                                t2 = eg.add(("INV", eg.add(("AND2", n_p, q))))
                                                xor_form = eg.add(("INV", eg.add(("AND2", t1, t2))))
                                                merges.append((cid, xor_form))

                    # Factoring Rule 2 (OR-over-AND dual -> exposes AOI21!):
                    # AND2(INV(AND2(INV(x), INV(y))), INV(AND2(INV(x), INV(z))))
                    # == (x + y)(x + z) == x + yz == INV(AND2(INV(x), INV(AND2(y, z))))
                    if budget_ok():
                        for a_in in invs.get(a, []):
                            for b_in in invs.get(b, []):
                                for nx1, ny1 in ands.get(a_in, []):
                                    for nx2, ny2 in ands.get(b_in, []):
                                        sh = None
                                        if nx1 == nx2:
                                            sh, o1, o2 = nx1, ny1, ny2
                                        elif nx1 == ny2:
                                            sh, o1, o2 = nx1, ny1, nx2
                                        elif ny1 == nx2:
                                            sh, o1, o2 = ny1, nx1, ny2
                                        elif ny1 == ny2:
                                            sh, o1, o2 = ny1, nx1, nx2
                                        if sh is not None and budget_ok():
                                            # sh is INV(x); o1 is INV(y), o2 is INV(z)
                                            for y in invs.get(o1, []):
                                                for z in invs.get(o2, []):
                                                    if not budget_ok():
                                                        break
                                                    nyz = eg.add(("INV", eg.add(("AND2", y, z))))
                                                    aoi = eg.add(("AND2", sh, nyz))
                                                    rhs = eg.add(("INV", aoi))
                                                    merges.append((cid, rhs))

        changed = False
        for x, y in merges:
            if eg.find(x) != eg.find(y):
                eg.union(x, y)
                changed = True
        eg.rebuild()
        if not changed:
            break


def match_pattern_egraph(pat, cid, eg, pi_classes, env=None):
    """Match a library pattern tree against an e-class in the e-graph.
    Yields tuples of unique input e-class ids (or repeated primary-input e-classes)."""
    if env is None:
        env = {}
    cid = eg.find(cid)
    kind = pat[0]

    if kind == "VAR":
        vname = pat[1]
        if vname in env:
            if env[vname] == cid and cid in pi_classes:
                yield dict(env), ()
        else:
            new_env = dict(env)
            new_env[vname] = cid
            yield new_env, (cid,)
        return

    if kind == "INV":
        for enode in eg.classes[cid]:
            if enode[0] == "INV":
                yield from match_pattern_egraph(pat[1], enode[1], eg, pi_classes, env)
        return

    if kind == "AND2":
        for enode in eg.classes[cid]:
            if enode[0] == "AND2":
                l_cid, r_cid = enode[1], enode[2]
                orders = ((l_cid, r_cid), (r_cid, l_cid)) if l_cid != r_cid else ((l_cid, r_cid),)
                for first_c, second_c in orders:
                    for env1, ins1 in match_pattern_egraph(pat[1], first_c, eg, pi_classes, env):
                        for env2, ins2 in match_pattern_egraph(pat[2], second_c, eg, pi_classes, env1):
                            yield env2, ins1 + ins2


def collect_egraph_matches(eg, pi_classes):
    """Precompute deduplicated (cell_name, area, delay, ordered_input_cids) per e-class."""
    matches = {cid: [] for cid in eg.classes}
    for cid in eg.classes:
        seen = set()
        for cell_name, pat, area, delay in LIBRARY:
            for env, ins in match_pattern_egraph(pat, cid, eg, pi_classes):
                # Canonical order of pattern variables so cell semantics are exact
                if cell_name == "INV":
                    pin_cids = (env["a"],)
                elif cell_name in ("NAND2", "AND2", "NOR2", "XNOR2", "XOR2"):
                    pin_cids = (env["a"], env["b"])
                else:
                    pin_cids = (env["a"], env["b"], env["c"])
                key = (cell_name, pin_cids)
                if key not in seen:
                    seen.add(key)
                    matches[cid].append((cell_name, area, delay, pin_cids))
    return matches


def extract_area_egraph(eg, root_cid, pi_classes, const_classes, matches):
    """Fixed-point Bellman-Ford extraction for exact minimum area in the e-graph."""
    INF = 10**12
    cost = {cid: INF for cid in eg.classes}
    choice = {}

    for cid, pi_name in pi_classes.items():
        cost[cid] = 0
        choice[cid] = ("PI", pi_name, ())
    for cid, val in const_classes.items():
        if cost[cid] > 0:
            cost[cid] = 0
            choice[cid] = ("CONST", val, ())

    for _ in range(len(eg.classes) + 5):
        changed = False
        for cid in eg.classes:
            best_c = cost[cid]
            best_ch = choice.get(cid)
            for cell_name, area, delay, pin_cids in matches[cid]:
                total = area
                ok = True
                for inp in pin_cids:
                    ic = cost[inp]
                    if ic >= INF:
                        ok = False
                        break
                    total += ic
                if ok and total < best_c:
                    best_c = total
                    best_ch = ("GATE", cell_name, pin_cids)
            if best_c < cost[cid]:
                cost[cid] = best_c
                choice[cid] = best_ch
                changed = True
        if not changed:
            break

    root_cid = eg.find(root_cid)
    return cost[root_cid], build_extracted_netlist(root_cid, choice)


def prune_pareto(entries):
    """Keep Pareto-optimal (arrival, area, choice) sorted by increasing arrival."""
    entries.sort(key=lambda item: (item[0], item[1]))
    frontier = []
    min_area = 10**12
    for arr, area, ch in entries:
        if area < min_area:
            if frontier and frontier[-1][0] == arr:
                frontier[-1] = (arr, area, ch)
            else:
                frontier.append((arr, area, ch))
            min_area = area
    return frontier


def extract_delay_egraph(eg, root_cid, pi_classes, const_classes, arrivals, matches):
    """Fixed-point Pareto-frontier extraction for exact (min delay, then min area)
    in the saturated e-graph."""
    frontiers = {cid: [] for cid in eg.classes}

    for cid, pi_name in pi_classes.items():
        t = arrivals.get(pi_name, 0)
        frontiers[cid].append((t, 0, ("PI", pi_name, ())))
    for cid, val in const_classes.items():
        frontiers[cid].append((0, 0, ("CONST", val, ())))
    for cid in eg.classes:
        if frontiers[cid]:
            frontiers[cid] = prune_pareto(frontiers[cid])

    for _ in range(len(eg.classes) + 5):
        changed = False
        for cid in eg.classes:
            candidates = list(frontiers[cid])
            for cell_name, area, delay, pin_cids in matches[cid]:
                in_fronts = [frontiers[inp] for inp in pin_cids]
                if any(not f for f in in_fronts):
                    continue

                # Combine Pareto frontiers of up to 3 inputs sequentially
                # Each state: (max_input_arrival, sum_area, chosen_child_indices)
                comb = [(0, 0, ())]
                for f in in_fronts:
                    nxt = {}
                    for cur_t, cur_a, cur_idx in comb:
                        for idx, (ft, fa, _) in enumerate(f):
                            nt = cur_t if cur_t >= ft else ft
                            na = cur_a + fa
                            if nt not in nxt or na < nxt[nt][0]:
                                nxt[nt] = (na, cur_idx + (idx,))
                    # Prune intermediate frontier
                    comb = []
                    min_a = 10**12
                    for nt in sorted(nxt.keys()):
                        na, idx_tup = nxt[nt]
                        if na < min_a:
                            comb.append((nt, na, idx_tup))
                            min_a = na

                for in_t, in_a, idx_tup in comb:
                    out_t = in_t + delay
                    out_a = in_a + area
                    candidates.append((out_t, out_a, ("GATE", cell_name, pin_cids, idx_tup)))

            new_front = prune_pareto(candidates)
            old_sig = [(t, a) for t, a, _ in frontiers[cid]]
            new_sig = [(t, a) for t, a, _ in new_front]
            if new_sig != old_sig:
                frontiers[cid] = new_front
                changed = True
        if not changed:
            break

    root_cid = eg.find(root_cid)
    best_arr, best_area, _ = frontiers[root_cid][0]
    net = build_extracted_timing_netlist(root_cid, 0, frontiers)
    return best_arr, best_area, net


def build_extracted_netlist(cid, choice):
    kind = choice[cid][0]
    if kind == "PI":
        return ("PI", choice[cid][1])
    if kind == "CONST":
        return ("CONST", choice[cid][1])
    _, cell_name, pin_cids = choice[cid]
    children = tuple(build_extracted_netlist(c, choice) for c in pin_cids)
    return ("GATE", cell_name, children)


def build_extracted_timing_netlist(cid, idx, frontiers):
    _, _, ch = frontiers[cid][idx]
    kind = ch[0]
    if kind == "PI":
        return ("PI", ch[1])
    if kind == "CONST":
        return ("CONST", ch[1])
    _, cell_name, pin_cids, idx_tup = ch
    children = tuple(
        build_extracted_timing_netlist(c, child_idx, frontiers)
        for c, child_idx in zip(pin_cids, idx_tup)
    )
    return ("GATE", cell_name, children)


def eval_tree(tree, assign):
    vals = dict(assign)
    nodes = tree["nodes"]
    for name in postorder(tree):
        op, fanins = nodes[name]
        if op == "INV":
            vals[name] = 1 - vals[fanins[0]]
        else:
            vals[name] = vals[fanins[0]] & vals[fanins[1]]
    return vals[tree["root"]]


def eval_netlist(net, assign):
    kind = net[0]
    if kind == "PI":
        return assign[net[1]]
    if kind == "CONST":
        return net[1]
    cell = net[1]
    v = [eval_netlist(ch, assign) for ch in net[2]]
    if cell == "INV":
        return 1 - v[0]
    if cell == "NAND2":
        return 1 - (v[0] & v[1])
    if cell == "AND2":
        return v[0] & v[1]
    if cell == "NOR2":
        return 1 - (v[0] | v[1])
    if cell == "NAND3":
        return 1 - (v[0] & v[1] & v[2])
    if cell == "AOI21":
        return 1 - (v[0] | (v[1] & v[2]))
    if cell == "OAI21":
        return 1 - ((v[0] | v[1]) & v[2])
    if cell == "XNOR2":
        return 1 if v[0] == v[1] else 0
    if cell == "XOR2":
        return 1 if v[0] != v[1] else 0
    raise ValueError(f"Unknown cell: {cell}")


def _eval_tree_bits(tree, bits, mask):
    """eval_tree on every input vector at once: bit j of each int is vector j."""
    vals = dict(bits)
    nodes = tree["nodes"]
    for name in postorder(tree):
        op, fanins = nodes[name]
        if op == "INV":
            vals[name] = mask ^ vals[fanins[0]]
        else:
            vals[name] = vals[fanins[0]] & vals[fanins[1]]
    return vals[tree["root"]]


def _eval_netlist_bits(net, bits, mask):
    """eval_netlist on every input vector at once (same cell semantics)."""
    kind = net[0]
    if kind == "PI":
        return bits[net[1]]
    if kind == "CONST":
        return mask if net[1] else 0
    cell = net[1]
    v = [_eval_netlist_bits(ch, bits, mask) for ch in net[2]]
    if cell == "INV":
        return mask ^ v[0]
    if cell == "NAND2":
        return mask ^ (v[0] & v[1])
    if cell == "AND2":
        return v[0] & v[1]
    if cell == "NOR2":
        return mask ^ (v[0] | v[1])
    if cell == "NAND3":
        return mask ^ (v[0] & v[1] & v[2])
    if cell == "AOI21":
        return mask ^ (v[0] | (v[1] & v[2]))
    if cell == "OAI21":
        return mask ^ ((v[0] | v[1]) & v[2])
    if cell == "XNOR2":
        return mask ^ (v[0] ^ v[1])
    if cell == "XOR2":
        return v[0] ^ v[1]
    raise ValueError(f"Unknown cell: {cell}")


def verify_equivalence(tree, net):
    """Exhaustive for <= 10 inputs, else the same 1,024 random vectors (seed 999) as
    before; all vectors are simulated at once with Python ints as bit-vectors."""
    pis = tuple(sorted(tree["inputs"]))
    bits, mask = _input_vectors(pis)
    return _eval_tree_bits(tree, bits, mask) == _eval_netlist_bits(net, bits, mask)


@functools.lru_cache(maxsize=256)
def _input_vectors(pis):
    """Bit-vectors of every primary input; depends only on the input names, so cached."""
    if len(pis) <= 10:
        width = 1 << len(pis)
        bits = {p: 0 for p in pis}
        for m in range(width):
            for i, p in enumerate(pis):
                if (m >> i) & 1:
                    bits[p] |= 1 << m
    else:
        width = 1024
        rng = random.Random(999)
        bits = {p: 0 for p in pis}
        for j in range(width):
            for p in pis:  # same draw order as the original per-vector loop
                if rng.randint(0, 1):
                    bits[p] |= 1 << j
    return bits, (1 << width) - 1


def add_phase_choices(eg):
    """Single non-recursive bubble-pushing pass: for every existing non-const
    e-class c, add INV(INV(c)) into c's e-class so dual-phase patterns like
    NOR2(NAND3, NAND3) or OAI21 can match without structural polarity bias."""
    existing = list(eg.classes.keys())
    for cid in existing:
        cid = eg.find(cid)
        if any(n[0] == "CONST" for n in eg.classes[cid]):
            continue
        inv_c = eg.add(("INV", cid))
        dinv_c = eg.add(("INV", inv_c))
        eg.union(cid, dinv_c)
    eg.rebuild()


def _saturated_egraph(tree, max_iters=4, max_enodes=800):
    """Stages 1-3: build, arrival-aware balancing, bounded saturation, phase choices."""
    eg, root_cid = build_egraph_from_tree(tree)
    add_balanced_and_choices(eg, tree, tree["arrivals"])
    saturate(eg, max_iters=max_iters, max_enodes=max_enodes)
    add_phase_choices(eg)
    root_cid = eg.find(root_cid)

    pi_classes = {}
    const_classes = {}
    for cid, nodes in eg.classes.items():
        for enode in nodes:
            if enode[0] == "VAR":
                pi_classes[cid] = enode[1]
            elif enode[0] == "CONST":
                const_classes[cid] = enode[1]
    return eg, root_cid, pi_classes, const_classes


def _prepare_egraph(tree, max_iters=4, max_enodes=800):
    eg, root_cid, pi_classes, const_classes = _saturated_egraph(
        tree, max_iters=max_iters, max_enodes=max_enodes
    )
    matches = collect_egraph_matches(eg, pi_classes)
    return eg, root_cid, pi_classes, const_classes, matches


def _cpp_core():
    """The compiled matching/extraction core (experiments/egraph_core.cpp), or None.
    Set EGRAPH_NO_CPP=1 to force the pure-Python path."""
    if os.environ.get("EGRAPH_NO_CPP"):
        return None
    try:
        from experiments import egraph_fast
    except ImportError:
        try:
            import egraph_fast
        except ImportError:
            return None
    return egraph_fast if egraph_fast.available() else None


def solve_egraph_area(tree, max_iters=4, max_enodes=800, verify=True):
    core = _cpp_core()
    if core is not None:
        eg, root_cid, pi_classes, const_classes = _saturated_egraph(
            tree, max_iters=max_iters, max_enodes=max_enodes
        )
        area, net = core.extract_area(eg, root_cid, pi_classes, const_classes)
        if verify and not verify_equivalence(tree, net):
            raise AssertionError("E-graph area extraction failed equivalence check!")
        return area, net, eg.num_classes(), eg.num_enodes()
    eg, root_cid, pi_classes, const_classes, matches = _prepare_egraph(
        tree, max_iters=max_iters, max_enodes=max_enodes
    )
    area, net = extract_area_egraph(eg, root_cid, pi_classes, const_classes, matches)
    if verify and not verify_equivalence(tree, net):
        raise AssertionError("E-graph area extraction failed equivalence check!")
    return area, net, eg.num_classes(), eg.num_enodes()


def solve_egraph_delay(tree, max_iters=4, max_enodes=800, verify=True):
    core = _cpp_core()
    if core is not None:
        eg, root_cid, pi_classes, const_classes = _saturated_egraph(
            tree, max_iters=max_iters, max_enodes=max_enodes
        )
        delay, area, net = core.extract_delay(
            eg, root_cid, pi_classes, const_classes, tree["arrivals"]
        )
        if verify and not verify_equivalence(tree, net):
            raise AssertionError("E-graph delay extraction failed equivalence check!")
        return delay, area, net, eg.num_classes(), eg.num_enodes()
    eg, root_cid, pi_classes, const_classes, matches = _prepare_egraph(
        tree, max_iters=max_iters, max_enodes=max_enodes
    )
    delay, area, net = extract_delay_egraph(
        eg, root_cid, pi_classes, const_classes, tree["arrivals"], matches
    )
    if verify and not verify_equivalence(tree, net):
        raise AssertionError("E-graph delay extraction failed equivalence check!")
    return delay, area, net, eg.num_classes(), eg.num_enodes()
