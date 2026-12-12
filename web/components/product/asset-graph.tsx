"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import { select } from "d3-selection";
import { zoom, zoomIdentity } from "d3-zoom";
import "d3-transition";

import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import type { GraphData, GraphNode } from "@/lib/product";

type Point = SimulationNodeDatum & { id: string; label: string; type: string; scope_status: string; findings_count: number; detail_url: string | null };
type Link = SimulationLinkDatum<Point> & { kind: string };

const WIDTH = 900;
const HEIGHT = 520;

const SCOPE_LABEL: Record<string, string> = {
  in_scope: "In scope",
  out_of_scope: "Out of scope",
  unknown: "Unknown scope",
};

/**
 * Target → asset graph. Positions come from a fixed d3-force run; pan and zoom
 * use d3-zoom. The backing data is derived from stored rows, not observed
 * network topology, and the caption says so.
 */
export function AssetGraph({ data }: { data: GraphData }) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [selected, setSelected] = useState<Point | null>(null);

  const { points, links } = useMemo(() => {
    const nodes: Point[] = data.nodes.map((n: GraphNode) => ({ ...n }));
    const edges: Link[] = data.edges.map((e) => ({ source: e.source, target: e.target, kind: e.kind }));
    if (nodes.length > 0) {
      const sim = forceSimulation(nodes)
        .force("link", forceLink<Point, Link>(edges).id((d) => d.id).distance(90).strength(0.7))
        .force("charge", forceManyBody().strength(-220))
        .force("center", forceCenter(WIDTH / 2, HEIGHT / 2))
        .force("collide", forceCollide(28))
        .stop();
      sim.tick(300);
    }
    return { points: nodes, links: edges };
  }, [data]);

  useEffect(() => {
    const svg = svgRef.current;
    const layer = svg?.querySelector<SVGGElement>("g.zoom-layer");
    if (!svg || !layer) return;
    const behaviour = zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.3, 3])
      .on("zoom", (event) => {
        layer.setAttribute("transform", event.transform.toString());
      });
    const selection = select(svg);
    selection.call(behaviour);
    selection.call(behaviour.transform, zoomIdentity);
    return () => {
      selection.on(".zoom", null);
    };
  }, [points]);

  if (points.length === 0) {
    return (
      <EmptyState
        title="No graph data yet"
        description="Authorized targets and their discovered assets appear here once an assessment is authorized and discovery stores assets."
      />
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_280px]">
      <div className="relative overflow-hidden rounded-lg border border-line bg-canvas-2">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label={`Graph of ${points.length} nodes and ${links.length} links`}
          className="h-[420px] w-full touch-none lg:h-[520px]"
        >
          <g className="zoom-layer">
            {links.map((l, i) => {
              const s = l.source as Point;
              const t = l.target as Point;
              return (
                <line key={i} x1={s.x} y1={s.y} x2={t.x} y2={t.y}
                  stroke="rgba(255,255,255,0.12)" strokeWidth={1} />
              );
            })}
            {points.map((p) => {
              const isTarget = p.type === "target";
              const out = p.scope_status === "out_of_scope";
              return (
                <g key={p.id} transform={`translate(${p.x ?? 0},${p.y ?? 0})`}
                  onClick={() => setSelected(p)} className="cursor-pointer"
                  role="button" tabIndex={0} aria-label={`${p.type} ${p.label}`}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") setSelected(p);
                  }}>
                  <circle r={18} fill="transparent" />
                  <circle r={isTarget ? 10 : 6}
                    fill={isTarget ? "var(--violet)" : out ? "var(--surface-3)" : "var(--accent)"}
                    stroke={selected?.id === p.id ? "var(--ink)" : out ? "var(--danger)" : "rgba(255,255,255,0.3)"}
                    strokeWidth={selected?.id === p.id ? 2 : 1} />
                  <text y={isTarget ? -16 : -12} textAnchor="middle"
                    className="pointer-events-none fill-[#939cab] text-[10px]">
                    {p.label.length > 28 ? `${p.label.slice(0, 27)}…` : p.label}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
        <p className="absolute bottom-2 left-3 text-[10px] text-faint">
          Drag to pan · scroll to zoom · click a node
        </p>
      </div>

      <div className="space-y-3">
        <div className="panel p-4">
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-faint">
            Legend
          </h3>
          <ul className="space-y-1.5 text-[12px] text-muted">
            <li className="flex items-center gap-2"><span className="size-3 rounded-full" style={{ background: "var(--violet)" }} /> Authorized target</li>
            <li className="flex items-center gap-2"><span className="size-3 rounded-full" style={{ background: "var(--accent)" }} /> Asset in scope</li>
            <li className="flex items-center gap-2"><span className="size-3 rounded-full border border-danger" style={{ background: "var(--surface-3)" }} /> Out of scope</li>
          </ul>
        </div>

        {selected ? (
          <div className="panel p-4" aria-live="polite">
            <div className="flex items-start justify-between gap-2">
              <h3 className="break-all text-[13px] font-medium text-ink">{selected.label}</h3>
              <Badge tone={selected.type === "target" ? "violet" : "blue"}>{selected.type}</Badge>
            </div>
            <dl className="mt-3 space-y-1.5 text-[12px]">
              <div className="flex justify-between gap-2">
                <dt className="text-muted">Scope</dt>
                <dd className="text-ink">{SCOPE_LABEL[selected.scope_status] ?? selected.scope_status}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-muted">Findings</dt>
                <dd className="font-mono text-ink">{selected.findings_count}</dd>
              </div>
            </dl>
            {selected.detail_url ? (
              <a href={selected.detail_url} className="mt-3 inline-block text-[12px] text-accent hover:underline">
                Open details →
              </a>
            ) : null}
          </div>
        ) : (
          <p className="text-[12px] text-muted">Select a node to see details.</p>
        )}
        <p className="text-[11px] text-faint">
          Built from {data.generated_from.replaceAll("_", " ")}. This is not an
          observed network topology.
        </p>
      </div>
    </div>
  );
}
