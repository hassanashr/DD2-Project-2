def parse_tree(path):
    inputs = set()
    arrivals = {}
    nodes = {}
    root = None

    with open(path) as f:
        for line in f:
            tokens = line.split("#", 1)[0].split()
            if not tokens:
                continue

            if tokens[0] == ".inputs":
                inputs.update(tokens[1:])
            elif tokens[0] == ".arrival":
                arrivals[tokens[1]] = int(tokens[2])
            elif tokens[0] == ".node":
                name, op = tokens[1], tokens[2]
                children = tuple(tokens[3:])
                nodes[name] = (op, children)
            elif tokens[0] == ".root":
                root = tokens[1]

    for inp in inputs:
        arrivals.setdefault(inp, 0)

    return {
        "inputs": inputs,
        "arrivals": arrivals,
        "nodes": nodes,
        "root": root,
    }


def postorder(tree):
    order = []
    stack = [(tree["root"], False)]
    nodes = tree["nodes"]

    while stack:
        u, done = stack.pop()
        if done:
            order.append(u)
            continue
        stack.append((u, True))
        _, children = nodes[u]
        for child in reversed(children):
            if child in nodes:
                stack.append((child, False))

    return order
