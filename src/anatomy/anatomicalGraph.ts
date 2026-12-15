import type { BodyRegionId, ValidationStatus } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';

export type AnatomicalSystemId =
  | 'brachial_plexus'
  | 'cervical_non_bp'
  | 'cranial'
  | 'autonomic'
  | 'lumbosacral'
  | 'spinal_neuraxial'
  | 'thoracoabdominal_nerve'
  | 'vascular_arterial'
  | 'vascular_venous'
  | 'musculoskeletal'
  | 'fascial'
  | 'visceral'
  | 'cutaneous';

export type PlexusTrack =
  | 'bp_root'
  | 'bp_trunk'
  | 'bp_division'
  | 'bp_cord'
  | 'bp_terminal'
  | 'bp_collateral'
  | 'non_bp_cervical'
  | 'non_bp_autonomic'
  | 'non_bp_cranial'
  | 'vascular'
  | 'lumbosacral'
  | 'spinal'
  | 'fascia_plane'
  | 'other';

export interface CalibreSampleSpec {
  sNorm: number;
  semiMajorM: number;
  semiMinorM: number;
  rollRad: number;
  areaM2: number;
}

export interface CalibreProfileSpec {
  structureId: string;
  lengthM: number;
  proximalSemiMajorM: number;
  proximalSemiMinorM: number;
  proximalAreaM2: number;
  distalSemiMajorM: number;
  distalSemiMinorM: number;
  distalAreaM2: number;
  minAreaM2: number;
  maxAreaM2: number;
  samples: CalibreSampleSpec[];
}

export interface CrossRegionalExit {
  boundary: 'superior' | 'inferior' | 'medial' | 'lateral' | 'anterior' | 'posterior' | 'distal_fov';
  targetRegion?: BodyRegionId | 'thorax_distal' | 'upper_limb_distal' | 'craniofacial' | 'pelvis_perineum';
  exitPointLocalM: Vec3Tuple;
  note: string;
}

export interface AnatomicalNode {
  key: string; // `${region}:${id}`
  id: string;
  region: BodyRegionId;
  name: string;
  category: string;
  system: AnatomicalSystemId;
  plexusTrack: PlexusTrack;
  isBrachialPlexus: boolean;
  parents: string[];
  children: string[];
  validationStatus: ValidationStatus;
  provenanceClass: string;
  fovExit: boolean;
  crossRegionalExits: CrossRegionalExit[];
  boundsLocalM: { min: Vec3Tuple; max: Vec3Tuple; center: Vec3Tuple };
  calibreProfile?: CalibreProfileSpec;
}

export interface AnatomicalEdge {
  id: string;
  region: BodyRegionId;
  parentId: string;
  childId: string;
  relationship:
    | 'root_to_trunk'
    | 'trunk_to_division'
    | 'division_to_cord'
    | 'cord_to_branch'
    | 'trunk_to_branch'
    | 'root_to_branch'
    | 'bifurcation'
    | 'continuation'
    | 'plexus_branch'
    | 'vascular_branch'
    | 'articular_branch'
    | 'neuraxial_continuation';
  plexusTrack: 'brachial_plexus' | 'non_bp' | 'vascular' | 'lumbosacral' | 'spinal';
  minSurfaceDistMm: number;
  bboxLowerBoundMm: number;
  tangentContinuityDeg?: number;
  expectedConnected: boolean;
  fovExit: boolean;
  validationStatus: ValidationStatus;
}

export interface AnatomicalGraphRegionMeta {
  regionId: BodyRegionId;
  stem: string;
  originBlender: Vec3Tuple;
  podWorldOffset: Vec3Tuple;
  structureCount: number;
  nonSkinCount: number;
}

export interface AnatomicalGraphData {
  schemaVersion: string;
  generatedAt: string;
  regions: Record<BodyRegionId, AnatomicalGraphRegionMeta>;
  nodes: AnatomicalNode[];
  edges: AnatomicalEdge[];
}

export const NON_BP_CERVICAL_IDS = new Set<string>([
  'phrenic_n',
  'vagus_n',
  'symp_trunk',
  'symp_ganglia',
  'rec_laryngeal_n',
  'scp_n',
  'accessory_n',
  'glossophar_n',
  'hypoglossal_n',
]);

export class AnatomicalGraph {
  private readonly data: AnatomicalGraphData;
  private readonly nodesByKey: Map<string, AnatomicalNode>;
  private readonly nodesByRegion: Map<BodyRegionId, AnatomicalNode[]>;
  private readonly edgesByRegion: Map<BodyRegionId, AnatomicalEdge[]>;

  constructor(data: AnatomicalGraphData) {
    this.data = data;
    this.nodesByKey = new Map<string, AnatomicalNode>();
    this.nodesByRegion = new Map<BodyRegionId, AnatomicalNode[]>();
    this.edgesByRegion = new Map<BodyRegionId, AnatomicalEdge[]>();

    for (const node of data.nodes) {
      this.nodesByKey.set(`${node.region}:${node.id}`, node);
      const list = this.nodesByRegion.get(node.region) ?? [];
      list.push(node);
      this.nodesByRegion.set(node.region, list);
    }
    for (const edge of data.edges) {
      const list = this.edgesByRegion.get(edge.region) ?? [];
      list.push(edge);
      this.edgesByRegion.set(edge.region, list);
    }
  }

  getSchemaVersion(): string {
    return this.data.schemaVersion;
  }

  getRegionMeta(region: BodyRegionId): AnatomicalGraphRegionMeta | undefined {
    return this.data.regions[region];
  }

  getNode(region: BodyRegionId, id: string): AnatomicalNode | undefined {
    return this.nodesByKey.get(`${region}:${id}`);
  }

  getNodesInRegion(region: BodyRegionId): readonly AnatomicalNode[] {
    return this.nodesByRegion.get(region) ?? [];
  }

  getEdgesInRegion(region: BodyRegionId): readonly AnatomicalEdge[] {
    return this.edgesByRegion.get(region) ?? [];
  }

  getParents(region: BodyRegionId, id: string): AnatomicalNode[] {
    const n = this.getNode(region, id);
    if (!n) return [];
    const out: AnatomicalNode[] = [];
    for (const pid of n.parents) {
      const p = this.getNode(region, pid);
      if (p) out.push(p);
    }
    return out;
  }

  getChildren(region: BodyRegionId, id: string): AnatomicalNode[] {
    const n = this.getNode(region, id);
    if (!n) return [];
    const out: AnatomicalNode[] = [];
    for (const cid of n.children) {
      const c = this.getNode(region, cid);
      if (c) out.push(c);
    }
    return out;
  }

  isBrachialPlexus(id: string): boolean {
    const n = this.getNode('neck_bp', id);
    return !!n && n.isBrachialPlexus && !NON_BP_CERVICAL_IDS.has(id);
  }

  isNonBpCervical(id: string): boolean {
    return NON_BP_CERVICAL_IDS.has(id);
  }

  tracePath(region: BodyRegionId, fromId: string, toId: string): string[] | null {
    if (!this.getNode(region, fromId) || !this.getNode(region, toId)) return null;
    if (fromId === toId) return [fromId];
    const queue: string[][] = [[fromId]];
    const visited = new Set<string>([fromId]);
    while (queue.length > 0) {
      const path = queue.shift()!;
      const cur = path[path.length - 1];
      const node = this.getNode(region, cur);
      if (!node) continue;
      for (const nxt of node.children) {
        if (nxt === toId) return [...path, nxt];
        if (!visited.has(nxt)) {
          visited.add(nxt);
          queue.push([...path, nxt]);
        }
      }
    }
    return null;
  }

  getDisconnectedEdges(maxGapMm = 1.0): AnatomicalEdge[] {
    return this.data.edges.filter(
      (e) => e.expectedConnected && !e.fovExit && e.minSurfaceDistMm > maxGapMm,
    );
  }

  getFovExits(region: BodyRegionId): AnatomicalNode[] {
    return this.getNodesInRegion(region).filter((n) => n.fovExit || n.crossRegionalExits.length > 0);
  }

  validateIntegrity(maxGapMm = 1.0): { ok: boolean; errors: string[] } {
    const errors: string[] = [];
    for (const e of this.data.edges) {
      const parent = this.getNode(e.region, e.parentId);
      const child = this.getNode(e.region, e.childId);
      if (!parent) errors.push(`Missing parent node ${e.region}:${e.parentId} for edge ${e.id}`);
      if (!child) errors.push(`Missing child node ${e.region}:${e.childId} for edge ${e.id}`);
      if (e.expectedConnected && !e.fovExit && e.minSurfaceDistMm > maxGapMm) {
        errors.push(
          `Disconnected edge ${e.id} (${e.parentId} -> ${e.childId}): gap=${e.minSurfaceDistMm.toFixed(2)}mm > ${maxGapMm}mm`,
        );
      }
      if (e.region === 'neck_bp') {
        const pNonBp = NON_BP_CERVICAL_IDS.has(e.parentId);
        const cNonBp = NON_BP_CERVICAL_IDS.has(e.childId);
        if (e.plexusTrack === 'brachial_plexus' && (pNonBp || cNonBp)) {
          errors.push(`BP vs non-BP separation violated on edge ${e.id}`);
        }
        if ((pNonBp && child?.isBrachialPlexus) || (cNonBp && parent?.isBrachialPlexus)) {
          errors.push(`Mixed BP / non-BP link on edge ${e.id}`);
        }
      }
    }
    return { ok: errors.length === 0, errors };
  }
}
