def match_pattern(nodes, sig, pat, env=None):
    if env is None:
        env = {}

    kind = pat[0]

    if kind == "VAR":
        var = pat[1]
        if var in env:
            if env[var] == sig:
                yield env
        else:
            new_env = dict(env)
            new_env[var] = sig
            yield new_env
        return

    if sig not in nodes:
        return

    op, children = nodes[sig]
    if op != kind:
        return

    if kind == "INV":
        yield from match_pattern(nodes, children[0], pat[1], env)
    elif kind == "AND2":
        c1, c2 = children
        p1, p2 = pat[1], pat[2]
        for e1 in match_pattern(nodes, c1, p1, env):
            yield from match_pattern(nodes, c2, p2, e1)
        for e1 in match_pattern(nodes, c2, p1, env):
            yield from match_pattern(nodes, c1, p2, e1)
