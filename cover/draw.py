from xml.sax.saxutils import escape

COLORS = {
    "INV":   "#f4976c",
    "NAND2": "#52b788",
    "AND2":  "#64a6e8",
    "NOR2":  "#f4c44e",
    "NAND3": "#ea8fb4",
    "AOI21": "#9d8df1",
    "OAI21": "#66bb6a",
    "XNOR2": "#ef6f6c",
    "XOR2":  "#c68b59",
}


def parse_mapping(path):
    delay = None
    area = None
    pattern_roots = {}

    with open(path) as f:
        for line in f:
            tokens = line.split("#", 1)[0].split()
            if not tokens:
                continue
            if tokens[0] == "DELAY":
                delay = int(tokens[1])
            elif tokens[0] == "AREA":
                area = int(tokens[1])
            else:
                pattern_roots[tokens[1]] = tokens[0]

    return delay, area, pattern_roots


def assign_owners(tree, pattern_roots):
    nodes = tree["nodes"]
    owners = {}
    stack = [(tree["root"], tree["root"])]

    while stack:
        u, current_root = stack.pop()
        if u in pattern_roots:
            current_root = u
        owners[u] = current_root
        _, children = nodes[u]
        for child in children:
            if child in nodes:
                stack.append((child, current_root))

    return owners


def build_layout(tree):
    nodes = tree["nodes"]
    x_step = 96
    y_step = 76
    margin_x = 70
    top_y = 95

    # Build explicit tree instances so repeated primary inputs draw cleanly as separate leaves
    leaf_idx = 0
    pos = {}          # draw_id -> (x, y)
    edges = []        # (parent_id, child_id, child_sig, is_internal)
    draw_nodes = []   # (draw_id, sig, is_internal)

    def place(sig, depth):
        nonlocal leaf_idx
        if sig not in nodes:
            draw_id = f"pi_{leaf_idx}_{sig}"
            x = margin_x + leaf_idx * x_step
            y = top_y + depth * y_step
            leaf_idx += 1
            pos[draw_id] = (x, y)
            draw_nodes.append((draw_id, sig, False))
            return draw_id, x

        _, children = nodes[sig]
        child_xs = []
        for c in children:
            cid, cx = place(c, depth + 1)
            edges.append((sig, cid, c, c in nodes))
            child_xs.append(cx)

        x = sum(child_xs) / len(child_xs)
        y = top_y + depth * y_step
        pos[sig] = (x, y)
        draw_nodes.append((sig, sig, True))
        return sig, x

    place(tree["root"], 0)
    return pos, edges, draw_nodes


def render_svg(tree, mapping_path):
    delay, area, pattern_roots = parse_mapping(mapping_path)
    owners = assign_owners(tree, pattern_roots)
    pos, edges, draw_nodes = build_layout(tree)
    nodes = tree["nodes"]
    arrivals = tree["arrivals"]

    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    used_cells = sorted(set(pattern_roots.values()))

    legend_width = max(140, len(used_cells) * 100 + 120)
    width = max(int(max(xs)) + 130, legend_width, 640)
    tree_bottom = int(max(ys)) + 45
    legend_y = tree_bottom + 28
    height = legend_y + 42

    title = f"Tree Cover — Area: {area}"
    if delay is not None:
        title += f", Delay: {delay}"

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="Helvetica, Arial, sans-serif">',
        f'  <title>{escape(title)}</title>',
        f'  <rect width="{width}" height="{height}" fill="#fcfcfb"/>',
        f'  <text x="28" y="34" font-size="18" font-weight="bold" fill="#111111">{escape(title)}</text>',
        f'  <text x="28" y="54" font-size="12" fill="#555555">'
        f'Thick colored edges stay inside one pattern; thin edges connect patterns; dashed lines are primary inputs.</text>',
    ]

    # Draw edges first so nodes sit cleanly on top
    for pid, cid, child_sig, is_internal in edges:
        x1, y1 = pos[pid]
        x2, y2 = pos[cid]
        if not is_internal:
            out.append(
                f'  <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#8a8984" stroke-width="1.5" stroke-dasharray="4 3"/>'
            )
        elif owners[pid] == owners[child_sig]:
            cell = pattern_roots[owners[pid]]
            color = COLORS.get(cell, "#888888")
            out.append(
                f'  <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="{color}" stroke-width="6" stroke-linecap="round"/>'
            )
        else:
            out.append(
                f'  <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#444444" stroke-width="1.8"/>'
            )

    # Draw nodes and leaves
    for draw_id, sig, is_internal in draw_nodes:
        x, y = pos[draw_id]
        if not is_internal:
            arr = arrivals.get(sig, 0)
            label = f"{sig} ({arr})" if (delay is not None or arr != 0) else sig
            out.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#777777"/>')
            out.append(
                f'  <text x="{x:.1f}" y="{y + 20:.1f}" font-size="12" fill="#333333" '
                f'text-anchor="middle">{escape(label)}</text>'
            )
        else:
            op, _ = nodes[sig]
            cell = pattern_roots[owners[sig]]
            color = COLORS.get(cell, "#cccccc")
            stroke_w = "2.2" if sig in pattern_roots else "1.2"
            out.append(
                f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="20" fill="{color}" '
                f'stroke="#111111" stroke-width="{stroke_w}"/>'
            )
            out.append(
                f'  <text x="{x:.1f}" y="{y - 2:.1f}" font-size="10" font-weight="bold" '
                f'fill="#111111" text-anchor="middle">{escape(sig)}</text>'
            )
            out.append(
                f'  <text x="{x:.1f}" y="{y + 11:.1f}" font-size="9" '
                f'fill="#111111" text-anchor="middle">{escape(op)}</text>'
            )
            if sig in pattern_roots:
                out.append(
                    f'  <text x="{x + 25:.1f}" y="{y - 8:.1f}" font-size="11" font-weight="bold" '
                    f'fill="#111111">{escape(cell)}</text>'
                )

    # Legend at the bottom
    out.append(
        f'  <line x1="24" y1="{tree_bottom}" x2="{width - 24}" y2="{tree_bottom}" '
        f'stroke="#dddddd" stroke-width="1"/>'
    )
    out.append(
        f'  <text x="28" y="{legend_y + 4}" font-size="12" font-weight="bold" fill="#222222">Legend:</text>'
    )
    lx = 92
    for cell in used_cells:
        color = COLORS.get(cell, "#cccccc")
        out.append(
            f'  <rect x="{lx}" y="{legend_y - 10}" width="16" height="16" rx="3" '
            f'fill="{color}" stroke="#111111" stroke-width="1"/>'
        )
        out.append(
            f'  <text x="{lx + 22}" y="{legend_y + 3}" font-size="12" fill="#222222">{escape(cell)}</text>'
        )
        lx += 95

    out.append("</svg>")
    return "\n".join(out)
