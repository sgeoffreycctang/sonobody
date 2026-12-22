import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type { BodyRegionId, SonoPrimitiveType, ValidationStatus, VesselKind } from '../core/contracts';
import type { AnatomicalGraphData } from './anatomicalGraph';

export interface RegionalStructureManifestEntry {
  id: string;
  name: string;
  category: string;
  tris: number;
  center: [number, number, number];
  min: [number, number, number];
  max: [number, number, number];
  note?: string;
  validationStatus?: ValidationStatus;
  masterId?: string;
  primitiveType?: SonoPrimitiveType;
  vesselKind?: VesselKind;
  sheetThicknessMm?: number;
  sheetAnisotropy?: number;
  continuityId?: string;
  layerRole?: string;
  parentOrganId?: string;
}

export interface RegionalManifest {
  origin_blender: [number, number, number];
  structures: RegionalStructureManifestEntry[];
  landmarks: Record<string, [number, number, number]>;
}

export interface LoadedRegionalBundle {
  regionId: BodyRegionId;
  manifest: RegionalManifest;
  meshesById: Map<string, THREE.Mesh>;
  root: THREE.Group;
  graph?: AnatomicalGraphData;
}

export function validateModelsBase(raw: string | null | undefined): string | null {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return null;
  if (trimmed.includes('..') || trimmed.includes('\\') || trimmed.includes(':') || trimmed.includes('?') || trimmed.includes('#')) {
    return null;
  }
  if (!/^\/[a-zA-Z0-9._/-]*$/.test(trimmed)) return null;
  const segments = trimmed.split('/');
  if (segments.some((seg) => seg === '.' || seg === '..')) return null;
  const normalized = trimmed.replace(/\/+$/, '');
  return normalized || '/';
}

export function getModelsBaseOverride(search?: string): string | null {
  const rawSearch =
    search !== undefined
      ? search
      : (typeof window !== 'undefined' && typeof window.location?.search === 'string'
          ? window.location.search
          : '');
  if (!rawSearch) return null;
  const raw = new URLSearchParams(rawSearch).get('modelsBase');
  return validateModelsBase(raw);
}

export function getModelsBase(search?: string): string {
  return getModelsBaseOverride(search) ?? '/models';
}

export function resolveModelsUrl(assetPath: string, modelsBaseOverride?: string | null): string {
  const override =
    modelsBaseOverride !== undefined
      ? validateModelsBase(modelsBaseOverride)
      : getModelsBaseOverride();
  if (!override) return assetPath;

  const basePrefix = override === '/' ? '' : override;
  const modelsMatch = /^\/?models\/(.+)$/.exec(assetPath);
  if (modelsMatch) {
    return `${basePrefix}/${modelsMatch[1]}`;
  }
  if (!assetPath.startsWith('/') && !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(assetPath)) {
    return `${basePrefix}/${assetPath}`;
  }
  return assetPath;
}

export async function loadJsonAsset<T>(
  url: string,
  fetcher: typeof fetch = fetch,
  modelsBaseOverride?: string | null,
): Promise<T> {
  const resolvedUrl = resolveModelsUrl(url, modelsBaseOverride);
  const resp = await fetcher(resolvedUrl);
  if (!resp.ok) {
    throw new Error(`Failed to load asset ${resolvedUrl}: HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export async function loadRegionalGlbScene(
  source: string | ArrayBuffer,
  modelsBaseOverride?: string | null,
): Promise<THREE.Group> {
  await MeshoptDecoder.ready;
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const resolvedSource = typeof source === 'string' ? resolveModelsUrl(source, modelsBaseOverride) : source;
  const gltf: any = await new Promise((resolve, reject) => {
    if (typeof resolvedSource === 'string') {
      loader.load(resolvedSource, resolve, undefined, reject);
    } else {
      loader.parse(resolvedSource, '', resolve, reject);
    }
  });
  return gltf.scene as THREE.Group;
}

export function indexMeshesFromScene(
  scene: THREE.Object3D,
  manifest: RegionalManifest,
): Map<string, THREE.Mesh> {
  const byMeta = new Map(manifest.structures.map((s) => [s.id, s]));
  const knownIds = new Set(byMeta.keys());
  const byId = new Map<string, THREE.Mesh>();
  const metaKeys: ReadonlyArray<keyof RegionalStructureManifestEntry> = [
    'masterId',
    'primitiveType',
    'vesselKind',
    'sheetThicknessMm',
    'sheetAnisotropy',
    'continuityId',
    'layerRole',
    'parentOrganId',
  ];
  scene.traverse((obj: THREE.Object3D) => {
    const mesh = obj as THREE.Mesh;
    if (!mesh.isMesh) return;
    const candidate =
      (mesh.userData?.id as string | undefined) ||
      mesh.name ||
      (mesh.parent?.userData?.id as string | undefined) ||
      mesh.parent?.name ||
      '';
    if (candidate && knownIds.has(candidate)) {
      const mEntry = byMeta.get(candidate)!;
      const parentData = (mesh.parent?.userData && typeof mesh.parent.userData === 'object') ? mesh.parent.userData : {};
      for (const k of metaKeys) {
        const val = mEntry[k] ?? mesh.userData?.[k] ?? parentData[k];
        if (val !== undefined && val !== null) {
          mesh.userData[k] = val;
        }
      }
      byId.set(candidate, mesh);
    }
  });
  return byId;
}

export async function loadRegionalAnatomyBundle(
  regionId: BodyRegionId,
  manifestUrl: string,
  glbSource: string | ArrayBuffer,
  graphUrl?: string,
  fetcher: typeof fetch = fetch,
  modelsBaseOverride?: string | null,
): Promise<LoadedRegionalBundle> {
  const [manifest, root, graph] = await Promise.all([
    loadJsonAsset<RegionalManifest>(manifestUrl, fetcher, modelsBaseOverride),
    loadRegionalGlbScene(glbSource, modelsBaseOverride),
    graphUrl ? loadJsonAsset<AnatomicalGraphData>(graphUrl, fetcher, modelsBaseOverride) : Promise.resolve(undefined),
  ]);
  const meshesById = indexMeshesFromScene(root, manifest);
  return {
    regionId,
    manifest,
    meshesById,
    root,
    graph,
  };
}
