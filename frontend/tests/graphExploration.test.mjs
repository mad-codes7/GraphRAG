import { test } from 'node:test';
import assert from 'node:assert/strict';
import { shortestPath, graphCommunities, matchesUpdateDate } from '../src/utils/graphExploration.ts';

const nodes = ['a', 'b', 'c', 'd'];
const edges = [{ id: 'ab', sourceId: 'a', targetId: 'b' }, { id: 'bc', sourceId: 'b', targetId: 'c' }];
test('shortest path includes exact edges in traversal order', () => {
  assert.deepEqual(shortestPath(nodes, edges, 'a', 'c'), { nodes: ['a', 'b', 'c'], edges: ['ab', 'bc'] });
});
test('direction is respected when requested', () => {
  assert.equal(shortestPath(nodes, edges, 'c', 'a', true), null);
  assert.deepEqual(shortestPath(nodes, edges, 'c', 'a').edges, ['bc', 'ab']);
});
test('disconnected and unknown entities have no path', () => {
  assert.equal(shortestPath(nodes, edges, 'a', 'd'), null);
  assert.equal(shortestPath(nodes, edges, 'missing', 'a'), null);
});
test('identical start and end is a zero-hop path', () => {
  assert.deepEqual(shortestPath(nodes, edges, 'a', 'a'), { nodes: ['a'], edges: [] });
});
test('communities are deterministic and keep isolated entities separate', () => {
  const groups = graphCommunities(nodes, edges);
  assert.deepEqual(groups, graphCommunities(nodes, edges));
  assert.equal(groups.get('a'), groups.get('c'));
  assert.notEqual(groups.get('a'), groups.get('d'));
});
test('date filtering excludes future thresholds and unknown timestamps', () => {
  assert.equal(matchesUpdateDate('2026-12-11T12:00:00Z', '2099-01-01'), false);
  assert.equal(matchesUpdateDate('2026-12-11T12:00:00Z', '2026-01-01'), true);
  assert.equal(matchesUpdateDate(undefined, '2026-01-01'), false);
  assert.equal(matchesUpdateDate('invalid', '2026-01-01'), false);
  assert.equal(matchesUpdateDate(undefined, ''), true);
});
