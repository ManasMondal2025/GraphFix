"""Bounded traversal of real exported relationships, scoped to selected manuals."""
from collections import defaultdict, deque


def traverse(edges: list[dict], seeds: list[str], *, max_depth: int = 3,
             max_nodes: int = 120, max_edges: int = 240) -> dict:
    if not 1 <= max_depth <= 4 or not 1 <= max_nodes <= 200 or not 1 <= max_edges <= 400:
        raise ValueError('Traversal budget outside supported bounds')
    adjacency = defaultdict(list)
    for edge in edges:
        adjacency[edge['source']].append((edge['target'], edge))
        adjacency[edge['target']].append((edge['source'], edge))
    selected_seeds = sorted(set(seeds))[:max_nodes]
    visited = {seed: 0 for seed in selected_seeds}
    queue = deque(selected_seeds)
    selected, seen = [], set()
    truncated = len(set(seeds)) > max_nodes
    while queue:
        node = queue.popleft()
        depth = visited[node]
        if depth >= max_depth:
            continue
        for neighbor, edge in sorted(adjacency[node], key=lambda item: (item[0], item[1]['type'])):
            key = (edge['source'], edge['type'], edge['target'])
            if key in seen:
                continue
            if len(selected) >= max_edges or (neighbor not in visited and len(visited) >= max_nodes):
                truncated = True
                continue
            if neighbor not in visited:
                visited[neighbor] = depth + 1
                queue.append(neighbor)
            seen.add(key)
            selected.append({**edge, 'depth': depth + 1, 'reached_from': node})
    return {'strategy': 'manual_scoped_breadth_first', 'seeds': selected_seeds,
            'budgets': dict(max_depth=max_depth, max_nodes=max_nodes, max_edges=max_edges),
            'nodes': [{'id': key, 'depth': value} for key, value in visited.items()],
            'edges': selected, 'truncated': truncated,
            'limitation': 'Graph connections establish documentary context, not causation.'}
