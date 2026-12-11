export interface ExploreEdge { id: string; sourceId: string; targetId: string }

export function matchesUpdateDate(updatedAt: string | undefined, since: string) {
  if (!since) return true;
  if (!updatedAt) return false;
  const timestamp = new Date(updatedAt).getTime(), threshold = new Date(`${since}T00:00:00`).getTime();
  return Number.isFinite(timestamp) && Number.isFinite(threshold) && timestamp >= threshold;
}

/** Breadth-first search returns a shortest path in the currently visible graph. */
export function shortestPath(nodes: string[], edges: ExploreEdge[], start: string, end: string, directed = false) {
  const allowed = new Set(nodes);
  if (!allowed.has(start) || !allowed.has(end)) return null;
  const adjacency = new Map(nodes.map(id => [id, [] as { node: string; edge: string }[]]));
  for (const edge of edges) {
    adjacency.get(edge.sourceId)?.push({ node: edge.targetId, edge: edge.id });
    if (!directed) adjacency.get(edge.targetId)?.push({ node: edge.sourceId, edge: edge.id });
  }
  const previous = new Map<string, { node: string; edge: string }>();
  const seen = new Set([start]), queue = [start];
  for (let head = 0; head < queue.length; head++) {
    const current = queue[head];
    if (current === end) {
      const route = [end], routeEdges: string[] = [];
      while (route[0] !== start) { const step = previous.get(route[0])!; route.unshift(step.node); routeEdges.unshift(step.edge); }
      return { nodes: route, edges: routeEdges };
    }
    for (const step of adjacency.get(current) || []) if (!seen.has(step.node) && allowed.has(step.node)) {
      seen.add(step.node); previous.set(step.node, { node: current, edge: step.edge }); queue.push(step.node);
    }
  }
  return null;
}

/** Deterministic label propagation for a lightweight community view. */
export function graphCommunities(nodes: string[], edges: ExploreEdge[]) {
  const adjacency = new Map(nodes.map(id => [id, new Set<string>()]));
  for (const edge of edges) { adjacency.get(edge.sourceId)?.add(edge.targetId); adjacency.get(edge.targetId)?.add(edge.sourceId); }
  const labels = new Map(nodes.map(id => [id, id]));
  const order = [...nodes].sort((a, b) => (adjacency.get(b)?.size || 0) - (adjacency.get(a)?.size || 0) || a.localeCompare(b));
  for (let iteration = 0; iteration < 12; iteration++) {
    let changed = false;
    for (const node of order) {
      const counts = new Map<string, number>();
      for (const neighbor of adjacency.get(node) || []) { const label = labels.get(neighbor); if (label) counts.set(label, (counts.get(label) || 0) + 1); }
      const candidates = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
      if (candidates[0] && labels.get(node) !== candidates[0][0]) { labels.set(node, candidates[0][0]); changed = true; }
    }
    if (!changed) break;
  }
  const distinct = [...new Set(labels.values())].sort();
  return new Map(nodes.map(id => [id, distinct.indexOf(labels.get(id)!) + 1]));
}
