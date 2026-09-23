import React, { useMemo, useRef, useEffect, useState, useCallback } from 'react';
import ForceGraph3D from 'react-force-graph-3d';
import SpriteText from 'three-spritetext';
import * as THREE from 'three';
import { Maximize2, RotateCcw } from 'lucide-react';
import type { Subgraph } from '../types';

interface GraphVisualizerProps {
  subgraph: Subgraph;
}

// Helper to apply opacity to hex colors
const hexToRgba = (hex: string, alpha: number) => {
  if (!hex || !hex.startsWith('#')) return `rgba(148, 163, 184, ${alpha})`;
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
};

export default function GraphVisualizer({ subgraph }: GraphVisualizerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const fgRef = useRef<any>(null);
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 });
  const [isAutoRotate, setIsAutoRotate] = useState(false);

  useEffect(() => {
    if (!containerRef.current) return;
    const { clientWidth, clientHeight } = containerRef.current;
    setDimensions({ width: clientWidth, height: clientHeight });
    
    const observer = new ResizeObserver(entries => {
      if (entries.length > 0) {
        const { width, height } = entries[0].contentRect;
        setDimensions({ width, height });
      }
    });

    observer.observe(containerRef.current);
    return () => observer.disconnect();
  }, []);

  const graphData = useMemo(() => {
    const nameToId = new Map<string, string>();
    
    const nodes = subgraph.nodes.map(n => {
      const stableId = n.id || n.name;
      nameToId.set(n.name, stableId);
      
      let color = '#3b82f6';
      if (n.type === 'PERSON') color = '#f43f5e';
      if (n.type === 'LOC' || n.type === 'ORGANIZATION') color = '#10b981';
      if (n.type === 'EVENT' || n.type === 'DATE') color = '#f59e0b';
      if (n.type === 'CONCEPT') color = '#8b5cf6';

      return {
        id: stableId,
        name: n.name,
        type: n.type || 'UNKNOWN',
        val: 1.5,
        color
      };
    });

    const links = subgraph.relationships
      .map(r => {
        const sourceName = r.source || (r.subject && r.subject.name);
        const targetName = r.target || (r.object && r.object.name);
        const typeName = r.type || r.predicate;
        
        const sourceId = nameToId.get(sourceName);
        const targetId = nameToId.get(targetName);
        
        return {
          source: sourceId,
          target: targetId,
          label: typeName
        };
      })
      .filter(l => l.source && l.target); 

    return { nodes, links };
  }, [subgraph]);

  const [highlightNodes, setHighlightNodes] = useState(new Set());
  const [highlightLinks, setHighlightLinks] = useState(new Set());
  const [hoverNode, setHoverNode] = useState(null);

  const handleNodeHover = useCallback((node: any) => {
    highlightNodes.clear();
    highlightLinks.clear();
    if (node) {
      highlightNodes.add(node);
      graphData.links.forEach((link: any) => {
        const sourceId = typeof link.source === 'object' ? link.source.id : link.source;
        const targetId = typeof link.target === 'object' ? link.target.id : link.target;
        if (sourceId === node.id || targetId === node.id) {
          highlightLinks.add(link);
          highlightNodes.add(link.source);
          highlightNodes.add(link.target);
        }
      });
    }

    setHoverNode(node || null);
    setHighlightNodes(new Set(highlightNodes));
    setHighlightLinks(new Set(highlightLinks));
  }, [graphData]);

  const handleNodeClick = useCallback((node: any) => {
    if (!fgRef.current) return;
    const distance = 80;
    const distRatio = 1 + distance/Math.hypot(node.x, node.y, node.z);
    fgRef.current.cameraPosition(
      { x: node.x * distRatio, y: node.y * distRatio, z: node.z * distRatio },
      node, 
      1500  
    );
  }, []);

  const handleResetCamera = useCallback(() => {
    if (!fgRef.current) return;
    fgRef.current.cameraPosition(
      { x: 0, y: 0, z: Math.max(graphData.nodes.length * 15, 300) },
      { x: 0, y: 0, z: 0 },
      1000
    );
  }, [graphData]);

  useEffect(() => {
    if (fgRef.current && graphData.nodes.length > 0) {
      fgRef.current.d3Force('link').distance(150);
      fgRef.current.d3Force('charge').strength(-600);
      setTimeout(handleResetCamera, 100);
    }
  }, [graphData, handleResetCamera]);

  return (
    <div className="w-full h-full relative bg-slate-950 overflow-hidden" ref={containerRef}>
      
      <div className="absolute top-4 left-4 z-10 flex flex-col gap-2">
        <button 
          onClick={handleResetCamera}
          className="p-2 bg-slate-900/60 backdrop-blur-md border border-slate-700/50 rounded-xl text-slate-300 hover:text-white hover:bg-slate-800/80 transition-all shadow-lg flex items-center justify-center group"
          title="Reset Camera"
        >
          <RotateCcw size={18} className="group-hover:-rotate-90 transition-transform duration-500" />
        </button>
      </div>

      {dimensions.width > 0 && dimensions.height > 0 && (
        <ForceGraph3D
          ref={fgRef}
          width={dimensions.width}
          height={dimensions.height}
          graphData={graphData}
          nodeId="id"
          nodeLabel="name"
          nodeRelSize={6}
          linkSource="source"
          linkTarget="target"
          linkColor={(link: any) => {
            const baseColor = link.source?.color || '#38bdf8';
            if (highlightLinks.has(link)) return baseColor;
            if (highlightLinks.size === 0) return hexToRgba(baseColor, 0.4);
            return 'rgba(148, 163, 184, 0.05)';
          }}
          // By adding linkResolution, the lines render as physical 3D tubes instead of flat 1D WebGL lines, respecting linkWidth
          linkResolution={8}
          linkWidth={(link: any) => highlightLinks.has(link) ? 5.0 : 3.0}
          linkDirectionalArrowLength={highlightLinks.size === 0 ? 3 : 6}
          linkDirectionalArrowRelPos={1}
          linkDirectionalParticles={(link: any) => highlightLinks.has(link) ? 5 : 0}
          linkDirectionalParticleWidth={3}
          linkDirectionalParticleSpeed={0.008}
          linkDirectionalParticleColor={(link: any) => link.source?.color || '#bae6fd'}
          onNodeHover={handleNodeHover}
          onNodeClick={handleNodeClick}
          nodeThreeObject={(node: any) => {
            const isHighlighted = highlightNodes.size === 0 || highlightNodes.has(node);
            const group = new THREE.Group();
            
            let geometry;
            if (node.type === 'PERSON') {
              geometry = new THREE.SphereGeometry(7, 32, 32);
            } else if (node.type === 'LOC' || node.type === 'ORGANIZATION') {
              geometry = new THREE.TorusGeometry(6, 2.5, 32, 100);
            } else if (node.type === 'EVENT' || node.type === 'DATE') {
              geometry = new THREE.IcosahedronGeometry(7, 1);
            } else {
              geometry = new THREE.TorusKnotGeometry(4.5, 1.5, 128, 16);
            }

            const material = new THREE.MeshPhysicalMaterial({ 
              color: node.color,
              metalness: 0.1,
              roughness: 0.2,
              transmission: isHighlighted ? 0.6 : 0.9, 
              thickness: 2.0,
              emissive: node.color,
              emissiveIntensity: isHighlighted ? 0.5 : 0.1,
              transparent: true,
              opacity: isHighlighted ? 0.95 : 0.3,
              clearcoat: 1.0,
              clearcoatRoughness: 0.1
            });
            
            const mesh = new THREE.Mesh(geometry, material);
            
            if (isHighlighted && highlightNodes.size > 0) {
              const light = new THREE.PointLight(node.color, 1.5, 60);
              group.add(light);
            }

            group.add(mesh);

            const sprite = new SpriteText(node.name);
            sprite.color = isHighlighted ? '#ffffff' : '#94a3b8';
            sprite.textHeight = isHighlighted ? 6 : 4;
            sprite.fontWeight = 'bold';
            sprite.position.set(0, 14, 0); 
            group.add(sprite);
            
            return group;
          }}
          linkThreeObjectExtend={true}
          linkThreeObject={(link: any) => {
            const isHighlighted = highlightLinks.has(link);
            const isDimmed = highlightLinks.size > 0 && !isHighlighted;
            const linkColor = link.source?.color || '#38bdf8';
            
            const sprite = new SpriteText(link.label);
            sprite.color = isHighlighted ? '#ffffff' : (isDimmed ? '#475569' : linkColor);
            sprite.textHeight = isHighlighted ? 4.5 : 3.5;
            sprite.fontWeight = isHighlighted ? 'bold' : 'normal';
            
            sprite.backgroundColor = isHighlighted ? hexToRgba(linkColor, 0.8) : (isDimmed ? 'transparent' : '#1e293b');
            sprite.padding = isHighlighted ? [3, 2] : [2, 1.5];
            sprite.borderRadius = 4;
            sprite.borderColor = isHighlighted ? '#ffffff' : hexToRgba(linkColor, 0.5);
            sprite.borderWidth = isHighlighted ? 1 : 0.5;
            
            sprite.material.depthTest = false;
            sprite.renderOrder = 999;
            
            return sprite;
          }}
          linkPositionUpdate={(sprite: any, { start, end }) => {
            const middlePos = Object.assign(...['x', 'y', 'z'].map(c => ({
              [c]: start[c] + (end[c] - start[c]) / 2
            })));
            Object.assign(sprite.position, middlePos);
          }}
        />
      )}
      
      {graphData.nodes.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center text-slate-400 font-medium">
          No graph data available
        </div>
      )}
    </div>
  );
}
