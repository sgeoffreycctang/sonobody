import * as THREE from 'three';
import presetsManifest from './presets_manifest.json' with { type: 'json' };
import type { BodyRegionId, ProbeKind } from '../core/contracts';
import type { PresetPositioning } from '../regions';

export interface SweepStep {
  t: number;
  slide: number;
  shift: number;
  rotate: number;
  tilt: number;
  rock: number;
  note: string;
}

export interface NeedleSpec {
  entry: [number, number];
  tip: [number, number];
  injRadii: [number, number];
}

export interface Preset {
  id: string;
  region: BodyRegionId;
  name: string;
  short: string;
  probe: ProbeKind;
  depth: number;
  gain: number;
  press: number;
  ready: boolean;
  pose: (landmarks: Record<string, THREE.Vector3>) => {
    anchor: THREE.Vector3;
    lat: THREE.Vector3;
    beam: THREE.Vector3;
  };
  caption: string;
  labels: string[];
  boneLabels: string[];
  requiredTargets?: string[];
  conditionalTargets?: string[];
  optionalContext?: string[];
  expectedOccluded?: string[];
  camera: { pos: [number, number, number]; target: [number, number, number] };
  positioning: PresetPositioning;
  sweep: SweepStep[];
  needle: NeedleSpec;
}

export interface TransducerManifestEntry {
  kind: 'convex' | 'linear';
  freq: number;
  radius: number;
  thetaMax: number;
  width: number;
  depth: number;
  focus: number;
}

export interface PresetManifestEntry {
  id: string;
  region: BodyRegionId;
  name: string;
  short: string;
  probe: ProbeKind;
  apertureWidthM: number;
  transducerWidthM: number;
  radiusM: number;
  thetaMaxRad: number;
  freqMHz: number;
  depthM: number;
  focusM: number;
  gainDb: number;
  pressMm: number;
  poseMode: string;
  rightLocalPose: {
    anchor: [number, number, number];
    lat: [number, number, number];
    beam: [number, number, number];
  };
  requiredTargets: string[];
  conditionalTargets: string[];
  optionalContext?: string[];
  expectedOccluded?: string[];
  labels: string[];
  boneLabels: string[];
  camera: { pos: [number, number, number]; target: [number, number, number] };
  positioning: PresetPositioning;
  sweep: SweepStep[];
  needle?: NeedleSpec;
  caption: string;
}

export interface PresetsManifestDocument {
  schemaVersion: string;
  generatedFrom: string;
  count: number;
  transducers: Record<ProbeKind, TransducerManifestEntry>;
  presets: PresetManifestEntry[];
}

export const EXPECTED_PRESET_IDS_BY_REGION: Readonly<Record<BodyRegionId, readonly string[]>> = Object.freeze({
  neck_bp: Object.freeze(['isb', 'stb', 'scb', 'ccb', 'axb', 'scp', 'ssb']),
  hip: Object.freeze(['peng', 'ificb', 'sficb', 'fem']),
  thorax_abd: Object.freeze(['pecs', 'sap', 'esp', 'tap', 'rsb', 'qlb']),
  spine_pain: Object.freeze(['l_neur', 'l_mbb', 'sij', 'caudal']),
  lower_limb: Object.freeze(['acb', 'pop', 'ipack', 'ankle_ptn', 'ankle_dpn']),
  head_face: Object.freeze(['gon', 'son', 'ion', 'mn', 'max_ppf', 'tmj_atn', 'parotid', 'submand']),
  upper_limb: Object.freeze(['elbow_median', 'elbow_radial', 'forearm_ulnar', 'wrist_carpal']),
});

const rawManifest = presetsManifest as unknown as PresetsManifestDocument;

export const PRESET_MANIFEST_VERSION: string = rawManifest.schemaVersion;
export const TRANSDUCER_MANIFEST: Readonly<Record<ProbeKind, TransducerManifestEntry>> = rawManifest.transducers;
export const PRESET_MANIFEST_ENTRIES: readonly PresetManifestEntry[] = rawManifest.presets;

export function getPresetManifestEntry(id: string): PresetManifestEntry | undefined {
  return PRESET_MANIFEST_ENTRIES.find((p) => p.id === id);
}

export function getPresetsByRegion(region: BodyRegionId): PresetManifestEntry[] {
  return PRESET_MANIFEST_ENTRIES.filter((p) => p.region === region);
}

export function validatePresetManifestCompleteness(): {
  ok: boolean;
  totalCount: number;
  missingIds: string[];
  regionMismatches: string[];
} {
  const byId = new Map(PRESET_MANIFEST_ENTRIES.map((p) => [p.id, p]));
  const missingIds: string[] = [];
  const regionMismatches: string[] = [];
  for (const [region, ids] of Object.entries(EXPECTED_PRESET_IDS_BY_REGION) as [BodyRegionId, readonly string[]][]) {
    for (const id of ids) {
      const entry = byId.get(id);
      if (!entry) {
        missingIds.push(id);
      } else if (entry.region !== region) {
        regionMismatches.push(`${id}: expected ${region}, got ${entry.region}`);
      }
    }
  }
  return {
    ok: missingIds.length === 0 && regionMismatches.length === 0 && PRESET_MANIFEST_ENTRIES.length === 38,
    totalCount: PRESET_MANIFEST_ENTRIES.length,
    missingIds,
    regionMismatches,
  };
}

const DEFAULT_NEEDLE: NeedleSpec = {
  entry: [0.016, 0.010],
  tip: [0.000, 0.020],
  injRadii: [0.006, 0.003],
};

/**
 * Construct runtime Preset array directly from canonical presets_manifest.json (R04).
 * Ensures Python calibration, static validation, and browser runtime consume one exact pose & bounds contract.
 */
export function buildRuntimePresets(): Preset[] {
  return PRESET_MANIFEST_ENTRIES.map((entry): Preset => ({
    id: entry.id,
    region: entry.region,
    name: entry.name,
    short: entry.short,
    probe: entry.probe,
    depth: entry.depthM,
    gain: entry.gainDb,
    press: entry.pressMm,
    ready: true,
    pose: () => {
      const beam = new THREE.Vector3(
        entry.rightLocalPose.beam[0],
        entry.rightLocalPose.beam[1],
        entry.rightLocalPose.beam[2],
      ).normalize();
      const lat = new THREE.Vector3(
        entry.rightLocalPose.lat[0],
        entry.rightLocalPose.lat[1],
        entry.rightLocalPose.lat[2],
      );
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      const anchor = new THREE.Vector3(
        entry.rightLocalPose.anchor[0],
        entry.rightLocalPose.anchor[1],
        entry.rightLocalPose.anchor[2],
      );
      return { anchor, lat, beam };
    },
    caption: entry.caption,
    labels: [...entry.labels],
    boneLabels: [...entry.boneLabels],
    requiredTargets: [...entry.requiredTargets],
    conditionalTargets: [...entry.conditionalTargets],
    optionalContext: entry.optionalContext ? [...entry.optionalContext] : [],
    expectedOccluded: entry.expectedOccluded ? [...entry.expectedOccluded] : [],
    camera: {
      pos: [...entry.camera.pos] as [number, number, number],
      target: [...entry.camera.target] as [number, number, number],
    },
    positioning: {
      ...entry.positioning,
      calWorld1: [...entry.positioning.calWorld1] as [number, number, number],
      calWorld2: [...entry.positioning.calWorld2] as [number, number, number],
    },
    sweep: entry.sweep.map((s) => ({ ...s })),
    needle: entry.needle
      ? {
          entry: [...entry.needle.entry] as [number, number],
          tip: [...entry.needle.tip] as [number, number],
          injRadii: [...entry.needle.injRadii] as [number, number],
        }
      : {
          entry: [...DEFAULT_NEEDLE.entry] as [number, number],
          tip: [...DEFAULT_NEEDLE.tip] as [number, number],
          injRadii: [...DEFAULT_NEEDLE.injRadii] as [number, number],
        },
  }));
}

export const HEAD_FACE_V3_LABEL_OVERRIDES: Readonly<Record<string, string>> = Object.freeze({
  mandibular_ant_n: 'Mandibular n. (V3 ant.)',
  mandibular_post_n: 'Mandibular n. (V3 post.)',
});

/**
 * Resolve disambiguated display label for a structure ID without modifying canonical
 * preset target IDs (in particular distinguishing V3 anterior vs posterior divisions).
 */
export function resolveStructureDisplayLabel(
  structureId: string,
  fallbackName?: string,
  shortMap?: Readonly<Record<string, string>>,
): string {
  if (structureId in HEAD_FACE_V3_LABEL_OVERRIDES) {
    return HEAD_FACE_V3_LABEL_OVERRIDES[structureId];
  }
  const mapped = shortMap?.[structureId];
  if (mapped) return mapped;
  return fallbackName ?? structureId;
}
