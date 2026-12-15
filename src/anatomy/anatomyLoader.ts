import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type { BodyRegionId, ValidationStatus } from '../core/contracts';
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

export async function loadJsonAsset<T>(url: string, fetcher: typeof fetch = fetch): Promise<T> {
  const resp = await fetcher(url);
  if (!resp.ok) {
    throw new Error(`Failed to load asset ${url}: HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
}

export async function loadRegionalGlbScene(source: string | ArrayBuffer): Promise<THREE.Group> {
  await MeshoptDecoder.ready;
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf: any = await new Promise((resolve, reject) => {
    if (typeof source === 'string') {
      loader.load(source, resolve, undefined, reject);
    } else {
      loader.parse(source, '', resolve, reject);
    }
  });
  return gltf.scene as THREE.Group;
}

export function indexMeshesFromScene(
  scene: THREE.Object3D,
  manifest: RegionalManifest,
): Map<string, THREE.Mesh> {
  const knownIds = new Set(manifest.structures.map((s) => s.id));
  const byId = new Map<string, THREE.Mesh>();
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
): Promise<LoadedRegionalBundle> {
  const [manifest, root, graph] = await Promise.all([
    loadJsonAsset<RegionalManifest>(manifestUrl, fetcher),
    loadRegionalGlbScene(glbSource),
    graphUrl ? loadJsonAsset<AnatomicalGraphData>(graphUrl, fetcher) : Promise.resolve(undefined),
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
