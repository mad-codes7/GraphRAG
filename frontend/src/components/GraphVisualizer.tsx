import { useMemo, useRef, useEffect, useState, useCallback } from 'react';
import ForceGraph3D from 'react-force-graph-3d';
import type { ForceGraphMethods, NodeObject, LinkObject } from 'react-force-graph-3d';
import SpriteText from 'three-spritetext';
import * as THREE from 'three';
import { Crosshair, MoveUpRight, Network, Orbit, RotateCcw, Search, Tags, X, Route, FileText, BookmarkPlus } from 'lucide-react';
import type { EvidenceSource, Subgraph } from '../types';
import { graphCommunities, shortestPath, matchesUpdateDate } from '../utils/graphExploration';
import DocumentViewer from './DocumentViewer';

type GraphNode = NodeObject<{ id: string; name: string; type: string; color: string; degree: number; radius: number; documents: string[] }>;
type GraphLink = LinkObject<GraphNode, { id: string; sourceId: string; targetId: string; label: string; documentId?: string; chunkId?: string; confidence?: number; alternativeValues?: string[] }>;
type SavedView = { id: string; label: string; groupBy: 'type' | 'document' | 'community'; layout: '2d' | '3d'; pathStart: string; pathEnd: string; directed: boolean; updatedSince: string };
type NodeVisual = { group: THREE.Group; body: THREE.Mesh<THREE.SphereGeometry, THREE.MeshStandardMaterial>; halo: THREE.Sprite; label: SpriteText };
type OrbitSettings = { autoRotate: boolean; autoRotateSpeed: number; enableDamping: boolean; dampingFactor: number };
const COLORS: Record<string, string> = {
  PERSON: '#7db4ff', ORGANIZATION: '#65d9b0', ORG: '#65d9b0', LOC: '#66d1df', LOCATION: '#66d1df',
  EVENT: '#f3bb70', DATE: '#f3bb70', CONCEPT: '#ba9bff', UNKNOWN: '#9baec9',
};
const readable = (text: string) => text.replace(/_/g, ' ').toLowerCase();
const endpoint = (value: unknown): string => {
  if (value && typeof value === 'object') { const node = value as { id?: string; name?: string }; return String(node.id ?? node.name ?? ''); }
  return String(value ?? '');
};

function makeGlowTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 64;
  const context = canvas.getContext('2d');
  if (context) {
    const glow = context.createRadialGradient(32, 32, 0, 32, 32, 32);
    glow.addColorStop(0, 'rgba(255,255,255,0.7)');
    glow.addColorStop(0.35, 'rgba(255,255,255,0.2)');
    glow.addColorStop(1, 'rgba(255,255,255,0)');
    context.fillStyle = glow; context.fillRect(0, 0, 64, 64);
  }
  return new THREE.CanvasTexture(canvas);
}

function disposeVisuals(groups: THREE.Group[], sharedGlow: THREE.Texture) {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  const textures = new Set<THREE.Texture>([sharedGlow]);
  for (const group of groups) group.traverse(object => {
    if (object instanceof THREE.Mesh || object instanceof THREE.Sprite) {
      if (object instanceof THREE.Mesh && object.geometry) geometries.add(object.geometry);
      const items = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of items) {
        materials.add(material);
        if ('map' in material && material.map instanceof THREE.Texture) textures.add(material.map);
      }
    }
  });
  geometries.forEach(geometry => geometry.dispose());
  materials.forEach(material => material.dispose());
  textures.forEach(texture => texture.dispose());
}

export default function GraphVisualizer({ subgraph }: { subgraph: Subgraph }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const fgRef = useRef<ForceGraphMethods<GraphNode, GraphLink> | undefined>(undefined);
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [showLabels, setShowLabels] = useState(true);
  const [autoRotate, setAutoRotate] = useState(false);
  const [typeFocus, setTypeFocus] = useState<string | null>(null);
  const [groupBy, setGroupBy] = useState<'type' | 'document' | 'community'>('type');
  const [layout, setLayout] = useState<'3d' | '2d'>('3d');
  const [pathOpen, setPathOpen] = useState(false);
  const [pathStart, setPathStart] = useState('');
  const [pathEnd, setPathEnd] = useState('');
  const [directed, setDirected] = useState(false);
  const [updatedSince, setUpdatedSince] = useState('');
  const [savedViews, setSavedViews] = useState<SavedView[]>(() => {
    try { const saved = JSON.parse(localStorage.getItem('graphrag_graph_views_v1') || '[]'); return Array.isArray(saved) ? saved.filter(item => ['type', 'document', 'community'].includes(item.groupBy) && ['2d', '3d'].includes(item.layout)).slice(0, 8) : []; } catch { return []; }
  });
  const [sourcePreview, setSourcePreview] = useState<EvidenceSource | null>(null);
  const [sourceClaim, setSourceClaim] = useState('');
  const [sourceError, setSourceError] = useState('');
  const sourceRequest = useRef<AbortController | null>(null);
  const engineReady = useRef(false);
  const engineData = useRef<object | null>(null);
  const hasFramed = useRef(false);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setDimensions({ width: Math.floor(entry.contentRect.width), height: Math.floor(entry.contentRect.height) });
    });
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  const graphData = useMemo(() => {
    const names = new Map<string, string>();
    const nodes: GraphNode[] = [];
    const seen = new Set<string>();
    for (const node of subgraph.nodes) {
      const id = String(node.id ?? node.name);
      names.set(node.name, id); names.set(id, id);
      if (seen.has(id)) continue;
      seen.add(id);
      const type = (node.type || 'UNKNOWN').toUpperCase();
      nodes.push({ id, name: node.name, type, color: COLORS[type] || COLORS.UNKNOWN, degree: 0, radius: 4, documents: [...(node.source_doc_ids || [])] });
    }
    const byId = new Map(nodes.map(node => [node.id, node]));
    const links: GraphLink[] = [];
    for (const [index, relationship] of subgraph.relationships.entries()) {
      if (!matchesUpdateDate(relationship.updated_at, updatedSince)) continue;
      const sourceId = names.get(endpoint(relationship.source || relationship.subject));
      const targetId = names.get(endpoint(relationship.target || relationship.object));
      if (!sourceId || !targetId) continue;
      links.push({ id: `edge-${index}`, source: sourceId, target: targetId, sourceId, targetId,
        label: String(relationship.type || relationship.predicate || 'RELATED TO'),
        documentId: relationship.source_doc_id, chunkId: relationship.source_chunk_id, confidence: relationship.confidence, alternativeValues: relationship.alternative_values });
      byId.get(sourceId)!.degree++; byId.get(targetId)!.degree++;
      if (relationship.source_doc_id) for (const id of [sourceId, targetId]) {
        const node = byId.get(id)!;
        if (!node.documents.includes(relationship.source_doc_id)) node.documents.push(relationship.source_doc_id);
      }
    }
    for (const node of nodes) node.radius = 3.8 + Math.min(4, Math.sqrt(node.degree) * 0.9);
    return { nodes: updatedSince ? nodes.filter(node => node.degree > 0) : nodes, links };
  }, [subgraph, updatedSince]);

  const communities = useMemo(() => graphCommunities(graphData.nodes.map(node => node.id), graphData.links), [graphData]);
  const route = useMemo(() => pathOpen && pathStart && pathEnd ? shortestPath(graphData.nodes.map(node => node.id), graphData.links, pathStart, pathEnd, directed) : null,
    [graphData, pathOpen, pathStart, pathEnd, directed]);
  const groups = useMemo(() => new Map(graphData.nodes.map(node => [node.id, groupBy === 'community' ? `Community ${communities.get(node.id)}` : groupBy === 'document' ? (node.documents[0] || 'Unlinked') : node.type])), [graphData, groupBy, communities]);
  const groupNames = useMemo(() => [...new Set(groups.values())].sort(), [groups]);
  const nodeColor = useCallback((node: GraphNode) => groupBy === 'type' ? node.color : ['#7db4ff', '#65d9b0', '#f3bb70', '#ba9bff', '#66d1df', '#ef97b2', '#d5ca87'][groupNames.indexOf(groups.get(node.id)!) % 7], [groupBy, groupNames, groups]);

  const selected = graphData.nodes.find(node => node.id === selectedId);
  const focused = graphData.nodes.find(node => node.id === (hoveredId ?? selected?.id));
  const activeLinks = useMemo(() => new Set(focused ? graphData.links.filter(link =>
    link.sourceId === focused.id || link.targetId === focused.id).map(link => link.id) : route?.edges || []), [graphData, focused, route]);
  const neighbors = useMemo(() => {
    const ids = new Set<string>(route?.nodes || []);
    if (focused) {
      ids.add(focused.id);
      for (const link of graphData.links) if (activeLinks.has(link.id)) { ids.add(link.sourceId); ids.add(link.targetId); }
    }
    return ids;
  }, [graphData, focused, activeLinks, route]);
  const searchResults = useMemo(() => search.trim() ? graphData.nodes.filter(node =>
    `${node.name} ${node.type}`.toLowerCase().includes(search.trim().toLowerCase())) : [], [graphData, search]);
  const types = useMemo(() => groupBy === 'type' ? Array.from(new Set(graphData.nodes.map(node => node.type)))
    .map(type => ({ type, label: readable(type), count: graphData.nodes.filter(node => node.type === type).length,
      color: COLORS[type] || COLORS.UNKNOWN })).sort((a, b) => b.count - a.count)
    : groupNames.map(type => { const node = graphData.nodes.find(item => groups.get(item.id) === type)!;
      return { type, label: groupBy === 'document' ? subgraph.document_names?.[type] || type : type,
        count: graphData.nodes.filter(item => groups.get(item.id) === type).length, color: nodeColor(node) }; }),
    [graphData, groupBy, groupNames, groups, nodeColor, subgraph.document_names]);

  // Allocate custom objects once per graph, rather than rebuilding meshes on hover.
  const visuals = useMemo(() => {
    const glow = makeGlowTexture();
    const geometry = new THREE.SphereGeometry(1, 20, 16);
    const nodes = new Map<string, NodeVisual>();
    const links = new Map(graphData.links.map(link => [link.id, new THREE.Group()]));
    for (const node of graphData.nodes) {
      const group = new THREE.Group();
      const body = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
        color: node.color, metalness: 0.28, roughness: 0.3, emissive: node.color, emissiveIntensity: 0.22, transparent: true,
      }));
      body.scale.setScalar(node.radius);
      const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: node.color,
        transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false }));
      halo.scale.setScalar(node.radius * 5);
      const label = new SpriteText(node.name.length > 34 ? `${node.name.slice(0, 32)}…` : node.name);
      label.fontFace = 'Inter, system-ui, sans-serif'; label.fontWeight = '500'; label.textHeight = 6;
      label.color = '#dae4f3'; label.backgroundColor = 'rgba(10, 17, 31, 0.82)';
      label.padding = [2, 1]; label.borderRadius = 3; label.position.set(0, node.radius + 6, 0);
      label.material.depthWrite = false;
      group.add(halo, body, label); nodes.set(node.id, { group, body, halo, label });
    }
    return { glow, nodes, links };
  }, [graphData]);

  const nodeObject = useCallback((node: GraphNode) => visuals.nodes.get(node.id)!.group, [visuals]);
  const linkObject = useCallback((link: GraphLink) => visuals.links.get(link.id)!, [visuals]);

  useEffect(() => () => disposeVisuals([
    ...Array.from(visuals.nodes.values(), visual => visual.group), ...visuals.links.values(),
  ], visuals.glow), [visuals]);

  useEffect(() => {
    for (const node of graphData.nodes) {
      const visual = visuals.nodes.get(node.id)!;
      const related = focused || route ? neighbors.has(node.id) :
        search.trim() ? searchResults.some(result => result.id === node.id) : !typeFocus || (groupBy === 'type' ? node.type : groups.get(node.id)) === typeFocus;
      const primary = focused?.id === node.id;
      visual.body.material.opacity = related ? 1 : 0.16;
      visual.body.material.color.set(nodeColor(node));
      visual.body.material.emissive.set(nodeColor(node));
      visual.halo.material.color.set(nodeColor(node));
      visual.body.material.emissiveIntensity = primary ? 0.65 : related ? 0.22 : 0.04;
      visual.body.scale.setScalar(node.radius * (primary ? 1.18 : 1));
      visual.halo.material.opacity = primary ? 0.85 : related ? 0.42 : 0.04;
      visual.label.visible = related && (Boolean(focused) || (showLabels && (graphData.nodes.length <= 60 || node.degree >= 3)));
      visual.label.material.opacity = related ? 1 : 0.1;
    }
    for (const link of graphData.links) {
      const group = visuals.links.get(link.id)!;
      const active = activeLinks.has(link.id);
      if (active && group.children.length === 0) {
        const label = new SpriteText(readable(link.label), 3.2, '#e1ebfa');
        label.backgroundColor = 'rgba(12, 22, 38, 0.94)'; label.padding = [2, 1]; label.borderRadius = 3;
        label.material.depthTest = false; label.material.depthWrite = false; label.renderOrder = 5;
        group.add(label);
      }
      group.visible = active;
    }
  }, [graphData, visuals, focused, neighbors, activeLinks, showLabels, search, searchResults, typeFocus, nodeColor, route, groupBy, groups]);

  useEffect(() => () => sourceRequest.current?.abort(), []);

  useEffect(() => {
    const graph = fgRef.current;
    if (!graph) return;
    const centers = new Map(groupNames.map((name, index) => [name, new THREE.Vector3(Math.cos(index * Math.PI * 2 / groupNames.length) * 65, Math.sin(index * Math.PI * 2 / groupNames.length) * 65, layout === '3d' ? (index % 2 ? 25 : -25) : 0)]));
    graph.d3Force('groups', groupBy === 'type' ? null : (alpha: number) => {
      for (const node of graphData.nodes) {
        const center = centers.get(groups.get(node.id)!)!;
        node.vx = (node.vx || 0) + (center.x - (node.x || 0)) * alpha * 0.04;
        node.vy = (node.vy || 0) + (center.y - (node.y || 0)) * alpha * 0.04;
        if (layout === '3d') node.vz = (node.vz || 0) + (center.z - (node.z || 0)) * alpha * 0.04;
      }
    });
    if (engineReady.current && engineData.current === graphData) graph.d3ReheatSimulation();
    hasFramed.current = false;
  }, [graphData, groups, groupNames, groupBy, layout, dimensions.width, dimensions.height]);

  const fitGraph = useCallback(() => fgRef.current?.zoomToFit(650, dimensions.width < 500 ? 58 : 85), [dimensions.width]);
  const ready = dimensions.width > 0 && dimensions.height > 0;
  useEffect(() => {
    const graph = fgRef.current;
    if (!graph || !ready) return;
    engineReady.current = false;
    graph.d3Force('link')?.distance(85);
    graph.d3Force('charge')?.strength(-210);
    // graphData starts the simulation after the library creates its layout.
    // Reheating here races that initialization and stops the render loop.
    const controls = graph.controls() as OrbitSettings;
    controls.enableDamping = true; controls.dampingFactor = 0.08; controls.autoRotateSpeed = 0.55;
    const ambient = new THREE.AmbientLight('#c8d9ff', 2);
    const key = new THREE.DirectionalLight('#ffffff', 2.5); key.position.set(80, 120, 160);
    const rim = new THREE.DirectionalLight('#668bff', 1.5); rim.position.set(-100, -40, -80);
    graph.lights([ambient, key, rim]);
    hasFramed.current = false;
    return () => { ambient.dispose(); key.dispose(); rim.dispose(); };
  }, [graphData, ready]);

  useEffect(() => {
    if (!ready) return;
    // Frame once while settling, then again onEngineStop with the final bounds.
    const timer = window.setTimeout(() => { fitGraph(); }, 350);
    return () => window.clearTimeout(timer);
  }, [graphData, dimensions.width, dimensions.height, ready, fitGraph, layout]);

  useEffect(() => {
    if (fgRef.current) (fgRef.current.controls() as OrbitSettings).autoRotate = autoRotate && !focused;
  }, [autoRotate, focused, ready]);

  const focusNode = useCallback((node: GraphNode) => {
    setSelectedId(node.id); setHoveredId(null); setSearch(''); setTypeFocus(null);
    if (!fgRef.current) return;
    const target = new THREE.Vector3(node.x || 0, node.y || 0, node.z || 0);
    const offset = fgRef.current.camera().position.clone().sub(target);
    if (offset.lengthSq() < 0.01) offset.set(0, 0, 1);
    offset.normalize().multiplyScalar(180).add(target);
    fgRef.current.cameraPosition(offset, target, 650);
  }, []);
  const resetLayout = () => {
    setSelectedId(null); setHoveredId(null); setSearch(''); setTypeFocus(null);
    // oxlint-disable-next-line react/immutability -- d3-force owns these mutable simulation nodes; release their drag pins.
    for (const node of graphData.nodes) { node.fx = undefined; node.fy = undefined; node.fz = undefined; }
    setPathStart(''); setPathEnd('');
    setUpdatedSince('');
    hasFramed.current = false; if (engineReady.current) fgRef.current?.d3ReheatSimulation(); fitGraph();
  };
  const saveView = () => {
    const view: SavedView = { id: String(Date.now()), label: `${groupBy} · ${layout.toUpperCase()} · ${new Date().toLocaleTimeString()}`, groupBy, layout, pathStart, pathEnd, directed, updatedSince };
    const next = [view, ...savedViews].slice(0, 8);
    try { localStorage.setItem('graphrag_graph_views_v1', JSON.stringify(next)); setSavedViews(next); }
    catch { setSourceError('This browser could not save the graph view.'); }
  };
  const openSource = async (link: GraphLink) => {
    sourceRequest.current?.abort();
    const controller = new AbortController(); sourceRequest.current = controller; setSourceError('');
    try {
      const response = await fetch(`http://localhost:8000/api/v1/documents/${encodeURIComponent(link.documentId!)}/chunks`, { signal: controller.signal });
      if (!response.ok) throw new Error('The original source passage could not be loaded.');
      const data = await response.json();
      const chunk = data.chunks.find((item: { id: string }) => item.id === link.chunkId);
      if (!chunk) throw new Error('This graph edge references an archived or unavailable chunk.');
      setSourceClaim(`${graphData.nodes.find(node => node.id === link.sourceId)?.name} ${readable(link.label)} ${graphData.nodes.find(node => node.id === link.targetId)?.name}`);
      setSourcePreview({ source_id: 'Graph source', document_id: link.documentId!, document_name: data.filename, chunk_id: chunk.id,
        text: chunk.text, page_start: chunk.page_start, page_end: chunk.page_end, score: null });
    } catch (cause) { if (!controller.signal.aborted) setSourceError(cause instanceof Error ? cause.message : 'Source unavailable'); }
  };
  const connections = selected ? graphData.links.filter(link => link.sourceId === selected.id || link.targetId === selected.id) : [];
  const buttonClass = 'p-2 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-400';

  return <div ref={containerRef} className="w-full h-full min-h-[260px] relative overflow-hidden bg-[#090f1a] text-slate-200">
    <div className="pointer-events-none absolute inset-0 opacity-30" style={{ backgroundImage: 'radial-gradient(#51617b 0.7px, transparent 0.7px)', backgroundSize: '24px 24px', maskImage: 'radial-gradient(ellipse at center, black, transparent 80%)' }} />
    <div style={{ position: 'absolute', inset: 0, zIndex: 0 }}>
    {ready && graphData.nodes.length > 0 && <ForceGraph3D<GraphNode, GraphLink>
      ref={fgRef} width={dimensions.width} height={dimensions.height} graphData={graphData}
      backgroundColor="#00000000" controlType="orbit" showNavInfo={false}
      numDimensions={layout === '2d' ? 2 : 3}
      nodeId="id" nodeLabel={() => ''} nodeVal={node => node.radius}
      nodeThreeObject={nodeObject}
      linkThreeObjectExtend linkThreeObject={linkObject}
      linkPositionUpdate={(object, { start, end }) => {
        object.position.set((start.x + end.x) / 2, (start.y + end.y) / 2 + 3, (start.z + end.z) / 2); return true;
      }}
      linkColor={link => focused || route ? activeLinks.has(link.id) ? '#9dbfe7' : '#233047' : '#516784'}
      linkOpacity={0.45} linkWidth={link => activeLinks.has(link.id) ? 0.9 : 0.35}
      linkDirectionalArrowLength={link => activeLinks.has(link.id) ? 3.8 : 2} linkDirectionalArrowRelPos={0.85}
      linkDirectionalParticles={link => activeLinks.has(link.id) ? 1 : 0}
      linkDirectionalParticleWidth={1.5} linkDirectionalParticleSpeed={0.004} linkDirectionalParticleColor={() => '#e1efff'}
      onNodeHover={node => setHoveredId(node?.id ?? null)} onNodeClick={focusNode}
      onBackgroundClick={() => { setSelectedId(null); setTypeFocus(null); }}
      onNodeDragEnd={node => { node.fx = node.x; node.fy = node.y; node.fz = node.z; }}
      warmupTicks={60} cooldownTicks={160} d3VelocityDecay={0.35}
      onEngineTick={() => { engineReady.current = true; engineData.current = graphData; }}
      onEngineStop={() => { if (!hasFramed.current) { fitGraph(); hasFramed.current = true; } }}
    />}
    </div>

    {subgraph.nodes.length > 0 && <>
      <div className="absolute top-3 inset-x-3 z-10 space-y-2">
        <div className="flex items-center justify-between gap-2 rounded-xl border border-white/10 bg-[#101927]/90 px-3 py-2 shadow-lg backdrop-blur-md">
          <div className="min-w-0 flex items-center gap-2.5"><Network size={16} className="text-sky-300 shrink-0" />
            <div className="min-w-0"><p className="text-xs font-semibold tracking-wide truncate">Knowledge graph</p>
              <p className="text-[10px] text-slate-500 mt-0.5">{graphData.nodes.length} entities <span className="mx-1">·</span> {graphData.links.length} connections</p></div>
          </div>
          <div className="flex items-center gap-0.5 shrink-0">
            <button type="button" onClick={() => setShowLabels(value => !value)} aria-label="Toggle entity labels" aria-pressed={showLabels} title="Toggle labels" className={`${buttonClass} ${showLabels ? 'bg-white/5 text-sky-200' : ''}`}><Tags size={15} /></button>
            <button type="button" onClick={() => setAutoRotate(value => !value)} aria-label="Toggle slow rotation" aria-pressed={autoRotate} title="Slow rotation" className={`${buttonClass} ${autoRotate ? 'bg-white/5 text-sky-200' : ''}`}><Orbit size={15} /></button>
            <button type="button" onClick={() => { setSelectedId(null); setHoveredId(null); fitGraph(); }} aria-label="Fit graph to view" title="Fit to view" className={buttonClass}><Crosshair size={15} /></button>
            <button type="button" onClick={resetLayout} aria-label="Reset graph layout" title="Reset layout and release pinned nodes" className={buttonClass}><RotateCcw size={14} /></button>
          </div>
        </div>
        <div className="flex items-center flex-wrap gap-2 text-[10px]">
          <select aria-label="Graph layout" value={layout} onChange={event => setLayout(event.target.value as '2d' | '3d')} className="rounded-lg border border-white/10 bg-[#101927] px-2 py-1.5 text-slate-300"><option value="3d">3D space</option><option value="2d">Flat view</option></select>
          <select aria-label="Group graph entities" value={groupBy} onChange={event => { setGroupBy(event.target.value as typeof groupBy); setTypeFocus(null); }} className="rounded-lg border border-white/10 bg-[#101927] px-2 py-1.5 text-slate-300"><option value="type">By entity type</option><option value="document">By document</option><option value="community">Communities</option></select>
          <button type="button" aria-expanded={pathOpen} onClick={() => { setPathOpen(value => !value); setSelectedId(null); setHoveredId(null); }} className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#101927] px-2 py-1.5 text-slate-300"><Route size={12} /> Find a path</button>
          <button type="button" title="Save graph view in this browser" aria-label="Save graph view" onClick={saveView} className="rounded-lg border border-white/10 bg-[#101927] p-1.5 text-slate-300"><BookmarkPlus size={13} /></button>
          {savedViews.length > 0 && <select aria-label="Restore saved graph view" value="" onChange={event => {
            const view = savedViews.find(item => item.id === event.target.value);
            if (!view) return;
            setGroupBy(view.groupBy); setTypeFocus(null); setLayout(view.layout); setPathStart(view.pathStart); setPathEnd(view.pathEnd); setDirected(view.directed); setUpdatedSince(view.updatedSince || ''); setPathOpen(Boolean(view.pathStart || view.pathEnd)); setSelectedId(null); setHoveredId(null);
          }} className="max-w-36 rounded-lg border border-white/10 bg-[#101927] px-2 py-1.5"><option value="">Saved views</option>{savedViews.map(view => <option key={view.id} value={view.id}>{view.label}</option>)}</select>}
          {groupBy !== 'type' && <span className="text-slate-500">{groupNames.length} {groupNames.length === 1 ? 'group' : 'groups'}{groupBy === 'community' ? ' · label propagation' : ''}</span>}
        </div>
        {subgraph.relationships.some(relationship => relationship.updated_at) && <label className="inline-flex items-center gap-2 text-[10px] text-slate-400">Updated since<input type="date" aria-label="Graph updated since" value={updatedSince} onChange={event => setUpdatedSince(event.target.value)} className="rounded border border-white/10 bg-[#101927] px-2 py-1" />{updatedSince && <button type="button" onClick={() => setUpdatedSince('')} className="underline">Clear</button>}</label>}
        {pathOpen && <div className="rounded-xl border border-white/10 bg-[#101927]/95 p-2 space-y-2">
          <div className="flex gap-2">
            <select aria-label="Path start entity" value={pathStart} onChange={event => { setPathStart(event.target.value); setSelectedId(null); setHoveredId(null); }} className="min-w-0 w-1/2 rounded bg-slate-800 px-2 py-1 text-xs"><option value="">Start entity</option>{graphData.nodes.map(node => <option key={node.id} value={node.id}>{node.name}</option>)}</select>
            <select aria-label="Path end entity" value={pathEnd} onChange={event => { setPathEnd(event.target.value); setSelectedId(null); setHoveredId(null); }} className="min-w-0 w-1/2 rounded bg-slate-800 px-2 py-1 text-xs"><option value="">End entity</option>{graphData.nodes.map(node => <option key={node.id} value={node.id}>{node.name}</option>)}</select>
          </div>
          <label className="flex items-center gap-2 text-[10px] text-slate-400"><input type="checkbox" checked={directed} onChange={event => setDirected(event.target.checked)} /> Follow relationship directions</label>
          {pathStart && pathEnd && <p role="status" className="text-[10px] text-sky-200">{route ? `${route.edges.length} hops: ${route.nodes.map(id => graphData.nodes.find(node => node.id === id)?.name).join(' → ')}` : 'No path in the currently displayed graph.'}</p>}
        </div>}
        <div className="relative">
          <div className="flex items-center gap-2 rounded-lg border border-white/10 bg-[#101927]/85 px-3 backdrop-blur-md">
            <Search size={13} className="text-slate-500 shrink-0" />
            <input aria-label="Find an entity in the graph" placeholder="Find an entity…" value={search} onChange={event => { setSearch(event.target.value); setSelectedId(null); setHoveredId(null); }}
              onKeyDown={event => { if (event.key === 'Enter' && searchResults[0]) focusNode(searchResults[0]); if (event.key === 'Escape') setSearch(''); }}
              className="min-w-0 flex-1 bg-transparent py-2 text-xs text-slate-200 placeholder:text-slate-500 outline-none" />
            {search && <button type="button" aria-label="Clear entity search" onClick={() => setSearch('')} className={buttonClass}><X size={12} /></button>}
          </div>
          {search.trim() && <div className="absolute top-full mt-1 w-full overflow-hidden rounded-lg border border-white/10 bg-[#101927] p-1 shadow-xl">
            {searchResults.length ? searchResults.slice(0, 6).map(node => <button key={node.id} type="button" onClick={() => focusNode(node)} className="w-full flex items-center gap-2 px-2 py-2 rounded-md text-left text-xs hover:bg-white/5 focus-visible:bg-white/10">
              <span className="h-2 w-2 rounded-full shrink-0" style={{ backgroundColor: node.color }} /><span className="truncate flex-1">{node.name}</span><span className="text-[9px] text-slate-500">{readable(node.type)}</span>
            </button>) : <p className="p-3 text-xs text-slate-500">No matching entities</p>}
          </div>}
        </div>
        <div className="flex flex-wrap gap-1.5">{types.map(({ type, label, count, color }) => <button key={type} type="button" onClick={() => { setTypeFocus(value => value === type ? null : type); setSelectedId(null); setHoveredId(null); }}
          aria-pressed={typeFocus === type} title={`Emphasize ${readable(type)} entities`}
          className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-1 text-[9px] backdrop-blur-md transition-colors ${typeFocus === type ? 'border-slate-400/50 bg-slate-700/80 text-white' : 'border-white/5 bg-[#101927]/80 text-slate-400 hover:border-white/20'}`}>
          <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: color }} /><span className="max-w-32 truncate">{label}</span><span className="text-slate-500">{count}</span>
        </button>)}</div>
      </div>
      <div className="absolute inset-x-3 bottom-3 z-10 pointer-events-none">
        {selected ? <div className="pointer-events-auto rounded-xl border border-white/10 bg-[#101927]/95 p-3 shadow-xl backdrop-blur-md">
          <div className="flex items-start gap-2.5"><span className="h-2.5 w-2.5 mt-1 rounded-full shrink-0" style={{ backgroundColor: selected.color, boxShadow: `0 0 12px ${selected.color}60` }} />
            <div className="flex-1 min-w-0"><p className="text-sm font-semibold break-words">{selected.name}</p><p className="text-[10px] text-slate-500 mt-1">{readable(selected.type)} <span className="mx-1">·</span> {selected.degree} connections</p></div>
            <button type="button" onClick={() => setSelectedId(null)} aria-label="Close entity details" className={buttonClass}><X size={14} /></button>
          </div>
          <div className="mt-2.5 max-h-28 overflow-y-auto space-y-0.5">{connections.map(link => {
            const target = graphData.nodes.find(node => node.id === (link.sourceId === selected.id ? link.targetId : link.sourceId));
            return target && <div key={link.id} className="flex items-center gap-1"><button type="button" onClick={() => focusNode(target)} className="min-w-0 flex-1 flex items-center gap-2 rounded-md px-2 py-1.5 text-left text-[10px] hover:bg-white/5">
              <span className="text-slate-500 shrink-0">{link.sourceId === selected.id ? '→' : '←'} {readable(link.label)}</span><span className="text-slate-300 truncate flex-1">{target.name}</span><MoveUpRight size={11} className="text-slate-600 shrink-0" />
            </button>{!!link.alternativeValues?.length && <span title={`Multiple source values: ${link.alternativeValues.join(', ')}. Review the sources; this may be a legitimate multi-value relationship.`} className="text-[9px] text-amber-300">Multiple values</span>}{link.documentId && link.chunkId && <button type="button" aria-label={`Open source for ${readable(link.label)}`} title={typeof link.confidence === 'number' ? `Open source · extraction score ${Math.round(link.confidence * 100)}%` : 'Open source passage'} onClick={() => openSource(link)} className="p-1.5 text-emerald-300 hover:bg-white/10 rounded"><FileText size={12} /></button>}</div>;
          })}</div>
        </div> : <div className="flex justify-between gap-2 px-1 text-[9px] text-slate-500"><span>Drag to orbit <span className="mx-1">·</span> Scroll to zoom</span><span>Click an entity to explore</span></div>}
      </div>
    </>}
    {sourceError && <p role="alert" className="absolute bottom-2 inset-x-3 z-20 rounded bg-red-950 p-2 text-xs text-red-200">{sourceError}</p>}
    {sourcePreview && <div className="absolute inset-y-0 right-0 z-30 w-full sm:w-[440px] max-w-full border-l border-white/10 shadow-2xl"><DocumentViewer source={sourcePreview} answer={sourceClaim} onClose={() => { sourceRequest.current?.abort(); setSourcePreview(null); }} /></div>}
    {!graphData.nodes.length && <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-slate-500"><Network size={32} strokeWidth={1} className="text-slate-600" /><p className="text-sm">{updatedSince ? 'No relationships match this date filter' : 'No graph data yet'}</p><p className="text-xs text-slate-600">{updatedSince ? 'Clear or change the date above.' : 'Ask a question or add a document to explore connections.'}</p></div>}
  </div>;
}
