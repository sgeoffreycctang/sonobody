import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import type { PlaneFrame } from './labelmap';
import type { ProbeSpec } from './usSim';
import {
  PRESET_MANIFEST_VERSION,
  buildRuntimePresets,
  getPresetManifestEntry,
  validatePresetManifestCompleteness,
  type NeedleSpec,
  type Preset,
  type SweepStep,
} from './education/presets';

export { PRESET_MANIFEST_VERSION, getPresetManifestEntry, validatePresetManifestCompleteness };
export type { NeedleSpec, Preset, SweepStep };

// True anatomical AIIS anterior ridge peak relative to the Z-Anatomy AIIS pin (hip pod-local)
export const aiisPeak = (lm: Record<string, THREE.Vector3>) =>
  (lm['Anterior inferior iliac spine'] ?? new THREE.Vector3(-0.038, 0.015, 0.048))
    .clone()
    .add(new THREE.Vector3(0.0073, 0.0084, 0.0053));

/**
 * Canonical 34-preset table loaded directly from src/education/presets_manifest.json (R04).
 * Single source of truth shared between TypeScript runtime and Python validation.
 */
export const PRESETS: Preset[] = buildRuntimePresets();

/** Analytical inverse of ProbePose.applyAngles(baseLat, baseBeam) for exact 3D quaternion pose decomposition. */
export function decomposeProbeAngles(
  baseLat: THREE.Vector3,
  baseBeam: THREE.Vector3,
  targetLat: THREE.Vector3,
  targetBeam: THREE.Vector3
): { rotate: number; tilt: number; rock: number } {
  const L0 = baseLat.clone().normalize();
  const D0 = baseBeam.clone().normalize();
  const E0 = new THREE.Vector3().crossVectors(L0, D0).normalize();

  const D = targetBeam.clone().normalize();
  const L = targetLat.clone().addScaledVector(D, -targetLat.dot(D));
  if (L.lengthSq() < 1e-6) {
    L.copy(L0).addScaledVector(D, -L0.dot(D));
  }
  L.normalize();
  const E = new THREE.Vector3().crossVectors(L, D).normalize();

  const sinTilt = THREE.MathUtils.clamp(-E.dot(D0), -0.999, 0.999);
  const tiltRad = Math.asin(sinTilt);
  const rotRad = Math.atan2(E.dot(L0), E.dot(E0));

  const L1 = L0.clone().applyAxisAngle(D0, rotRad);
  const E1 = new THREE.Vector3().crossVectors(L1, D0).normalize();
  const D2 = D0.clone().multiplyScalar(Math.cos(tiltRad)).addScaledVector(E1, Math.sin(tiltRad));
  const rockRad = Math.atan2(-D.dot(L1), D.dot(D2));

  return {
    rotate: THREE.MathUtils.radToDeg(rotRad),
    tilt: THREE.MathUtils.radToDeg(tiltRad),
    rock: THREE.MathUtils.radToDeg(rockRad),
  };
}

/** Barycentrically interpolated outward skin normal at a Raycaster intersection. */
export function smoothSkinNormal(hit: THREE.Intersection, rayDir: THREE.Vector3): THREE.Vector3 {
  const mesh = hit.object as THREE.Mesh;
  const geom = mesh.geometry;
  const pos = geom.attributes.position;
  const norm = geom.attributes.normal;
  let out = new THREE.Vector3();
  if (hit.face && norm && pos) {
    const { a, b, c } = hit.face;
    const va = new THREE.Vector3().fromBufferAttribute(pos, a);
    const vb = new THREE.Vector3().fromBufferAttribute(pos, b);
    const vc = new THREE.Vector3().fromBufferAttribute(pos, c);
    const inv = new THREE.Matrix4().copy(mesh.matrixWorld).invert();
    const lp = hit.point.clone().applyMatrix4(inv);
    const bary = new THREE.Vector3();
    THREE.Triangle.getBarycoord(lp, va, vb, vc, bary);
    const na = new THREE.Vector3().fromBufferAttribute(norm, a);
    const nb = new THREE.Vector3().fromBufferAttribute(norm, b);
    const nc = new THREE.Vector3().fromBufferAttribute(norm, c);
    out.addScaledVector(na, bary.x).addScaledVector(nb, bary.y).addScaledVector(nc, bary.z);
    const nm = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
    out.applyMatrix3(nm).normalize();
  } else if (hit.face) {
    const nm = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
    out.copy(hit.face.normal).applyMatrix3(nm).normalize();
  } else {
    out.copy(rayDir).negate();
  }
  if (out.lengthSq() < 1e-6) out.copy(rayDir).negate();
  if (out.dot(rayDir) > 0) out.negate();
  return out;
}

/** Probe pose: surface-hugging local basis + continuous fractional sliding, tilting, rocking, and rotating. */
export class ProbePose {
  anchor = new THREE.Vector3();
  lat = new THREE.Vector3(1, 0, 0);
  beam = new THREE.Vector3(0, 0, -1);
  podCenter = new THREE.Vector3(0, 0, 0);
  private sideSign = 1;
  private base = {
    anchor: new THREE.Vector3(),
    surfacePoint: new THREE.Vector3(),
    lat: new THREE.Vector3(1, 0, 0),
    beam: new THREE.Vector3(0, 0, -1),
    hasSurface: false,
    explicitAirborneOrDirect: false,
  };
  slide = 0; shift = 0; rotate = 0; tilt = 0; rock = 0;   // continuous float64 mm, mm, deg, deg, deg
  press = 10;                                              // mm of subcutaneous displacement (negative = lift-off gap)

  setPodCenter(center: THREE.Vector3) {
    this.podCenter.copy(center);
  }

  setSideSign(side: 'right' | 'left') {
    this.sideSign = side === 'left' ? -1 : 1;
  }

  getBaseInfo() {
    return {
      anchor: this.base.anchor.clone(),
      surfacePoint: this.base.surfacePoint.clone(),
      lat: this.base.lat.clone(),
      beam: this.base.beam.clone(),
      hasSurface: this.base.hasSurface,
    };
  }

  /** Resolve the closest skin entry point and outward normal along the current base beam (prevents far-wall misses). */
  resolveAnchorSurface(skin: THREE.Object3D | null): { point: THREE.Vector3; normal: THREE.Vector3 } {
    const usedDir = this.base.beam.clone().normalize();
    if (this.base.hasSurface) {
      let normal = usedDir.clone().negate();
      if (skin) {
        const rc = new THREE.Raycaster(this.base.surfacePoint.clone().addScaledVector(usedDir, -0.08), usedDir, 0, 0.25);
        const hits = rc.intersectObject(skin, true);
        if (hits.length) {
          let best = hits[0];
          let bestD = Math.abs(hits[0].distance - 0.08);
          for (let i = 1; i < hits.length; i++) {
            const d = Math.abs(hits[i].distance - 0.08);
            if (d < bestD) { best = hits[i]; bestD = d; }
          }
          normal = smoothSkinNormal(best, usedDir);
        }
      }
      return { point: this.base.surfacePoint.clone(), normal };
    }
    const p = this.base.anchor.clone();
    if (skin) {
      const rayBack = 0.22;
      const rc = new THREE.Raycaster(p.clone().addScaledVector(usedDir, -rayBack), usedDir, 0, 0.55);
      const hits = rc.intersectObject(skin, true);
      if (hits.length) {
        let best = hits[0];
        let bestDist = Math.abs(hits[0].distance - rayBack);
        for (let i = 1; i < hits.length; i++) {
          const d = Math.abs(hits[i].distance - rayBack);
          if (d < bestDist) { best = hits[i]; bestDist = d; }
        }
        return { point: best.point.clone(), normal: smoothSkinNormal(best, usedDir) };
      }
      const outXZ = new THREE.Vector3(p.x - this.podCenter.x, 0, p.z - this.podCenter.z);
      if (outXZ.lengthSq() > 1e-6) {
        outXZ.normalize();
        const inDir = outXZ.clone().negate();
        const rc2 = new THREE.Raycaster(p.clone().addScaledVector(outXZ, 0.25), inDir, 0, 0.5);
        const hits2 = rc2.intersectObject(skin, true);
        if (hits2.length) {
          return { point: hits2[0].point.clone(), normal: smoothSkinNormal(hits2[0], inDir) };
        }
      }
    }
    return {
      point: p.clone().addScaledVector(usedDir, -0.04),
      normal: usedDir.clone().negate(),
    };
  }

  setBase(anchor: THREE.Vector3, lat: THREE.Vector3, beam: THREE.Vector3, press = 10) {
    this.base.anchor.copy(anchor);
    this.base.beam.copy(beam).normalize();
    this.base.lat.copy(lat).addScaledVector(this.base.beam, -lat.dot(this.base.beam)).normalize();
    this.base.hasSurface = false;
    this.base.explicitAirborneOrDirect = false;
    this.slide = this.shift = this.rotate = this.tilt = this.rock = 0;
    this.press = press;
    this.apply();
  }

  /**
   * Set exact continuous world-space transducer frame without integer rounding or snapping
   * (used by fractional multi-preset sweeps like ISB -> STB -> SCB -> CCB -> AXB).
   */
  setExplicitWorldFrame(
    anchorWorld: THREE.Vector3,
    latWorld: THREE.Vector3,
    beamWorld: THREE.Vector3,
    pressMm = 8,
    skin: THREE.Object3D | null = null,
  ) {
    this.base.anchor.copy(anchorWorld);
    this.base.beam.copy(beamWorld).normalize();
    this.base.lat.copy(latWorld).addScaledVector(this.base.beam, -latWorld.dot(this.base.beam)).normalize();
    this.base.hasSurface = false;
    this.base.explicitAirborneOrDirect = false;
    this.slide = 0;
    this.shift = 0;
    this.rotate = 0;
    this.tilt = 0;
    this.rock = 0;
    this.press = pressMm;
    if (skin) {
      const surf = this.resolveAnchorSurface(skin);
      if (surf.point.distanceTo(anchorWorld) <= 0.035) {
        this.base.surfacePoint.copy(surf.point);
      } else {
        this.base.surfacePoint.copy(anchorWorld);
      }
      this.base.hasSurface = true;
    } else {
      this.base.surfacePoint.copy(anchorWorld);
      this.base.hasSurface = true;
    }
    this.apply();
  }

  /** Place and orient the probe directly onto any clicked/dragged skin surface point. */
  placeOnSurface(point: THREE.Vector3, outwardNormal: THREE.Vector3, smooth = false) {
    const oldBeam = this.base.beam.clone().normalize();
    let newBeam = outwardNormal.clone().negate().normalize();
    if (smooth && this.base.hasSurface) {
      newBeam = oldBeam.clone().lerp(newBeam, 0.28).normalize();
    }
    const q = new THREE.Quaternion().setFromUnitVectors(oldBeam, newBeam);
    const newLat = this.base.lat.clone().applyQuaternion(q);
    newLat.addScaledVector(newBeam, -newLat.dot(newBeam));
    if (newLat.lengthSq() < 1e-6) {
      newLat.set(1, 0, 0).addScaledVector(newBeam, -newBeam.x);
    }
    newLat.normalize();
    this.base.beam.copy(newBeam);
    this.base.lat.copy(newLat);
    if (smooth && this.base.hasSurface && this.base.surfacePoint.distanceTo(point) < 0.14) {
      this.base.surfacePoint.lerp(point, 0.34);
    } else {
      this.base.surfacePoint.copy(point);
    }
    this.base.anchor.copy(this.base.surfacePoint).addScaledVector(newBeam, 0.04);
    this.base.hasSurface = true;
    this.base.explicitAirborneOrDirect = false;
    this.slide = 0;
    this.shift = 0;
    this.apply();
  }

  /** Snap base lateral axis to the anatomical horizontal plane and set rotation (deg). */
  setAnatomicalAngle(deg: number) {
    const b = this.base.beam.clone().normalize();
    const ref = new THREE.Vector3().crossVectors(b, new THREE.Vector3(0, 1, 0));
    if (ref.lengthSq() < 1e-4) ref.set(1, 0, 0);
    ref.addScaledVector(b, -ref.dot(b)).normalize();
    this.base.lat.copy(ref);
    this.rotate = deg;
    this.apply();
  }

  /** Orient probe on any Anterior/Lateral/Posterior skin surface with consistent medial/lateral indicator direction. */
  setBodySurfacePose(
    point: THREE.Vector3,
    outwardNormal: THREE.Vector3,
    angleDeg: number,
    tiltDeg: number,
    rockDeg: number,
    pressMm?: number,
    _smooth = false
  ) {
    const newBeam = outwardNormal.clone().negate().normalize();
    const horiz = new THREE.Vector3().crossVectors(newBeam, new THREE.Vector3(0, 1, 0));
    if (horiz.lengthSq() < 1e-4) horiz.set(this.sideSign, 0, 0);
    horiz.normalize();
    if ((newBeam.z < -0.15 || newBeam.z > 0.25) && horiz.x * this.sideSign < 0) horiz.negate();
    this.base.beam.copy(newBeam);
    this.base.lat.copy(horiz);
    this.base.surfacePoint.copy(point);
    this.base.anchor.copy(point).addScaledVector(newBeam, 0.04);
    this.base.hasSurface = true;
    this.base.explicitAirborneOrDirect = false;
    this.slide = 0;
    this.shift = 0;
    this.rotate = angleDeg;
    this.tilt = tiltDeg;
    this.rock = rockDeg;
    if (pressMm !== undefined) this.press = pressMm;
    this.apply();
  }

  private applyAngles(baseLat: THREE.Vector3, baseBeam: THREE.Vector3) {
    const L = baseLat.clone().normalize();
    const D = baseBeam.clone().normalize();
    const qRot = new THREE.Quaternion().setFromAxisAngle(D, THREE.MathUtils.degToRad(this.rotate));
    L.applyQuaternion(qRot);
    const E = new THREE.Vector3().crossVectors(L, D).normalize();
    const qTilt = new THREE.Quaternion().setFromAxisAngle(L, THREE.MathUtils.degToRad(this.tilt));   // fan
    D.applyQuaternion(qTilt); E.applyQuaternion(qTilt);
    const qRock = new THREE.Quaternion().setFromAxisAngle(E, THREE.MathUtils.degToRad(this.rock));    // heel-toe
    D.applyQuaternion(qRock); L.applyQuaternion(qRock);
    return {
      lat: L.normalize(),
      depth: D.normalize(),
      elev: new THREE.Vector3().crossVectors(L, D).normalize(),
    };
  }

  apply() {
    const { anchor, surfacePoint, hasSurface, lat, beam } = this.base;
    const baseElev = new THREE.Vector3().crossVectors(lat, beam).normalize();
    const ang = this.applyAngles(lat, beam);
    this.lat.copy(ang.lat);
    this.beam.copy(ang.depth);
    const ref = hasSurface ? surfacePoint : anchor;
    this.anchor.copy(ref).addScaledVector(baseElev, this.slide / 1000).addScaledVector(lat, this.shift / 1000);
  }

  frame(skin: THREE.Object3D | null, ext: { uMin: number; uMax: number; vMin: number; vMax: number }): PlaneFrame {
    const baseElev = new THREE.Vector3().crossVectors(this.base.lat, this.base.beam).normalize();
    let ang = this.applyAngles(this.base.lat, this.base.beam);

    if (this.slide === 0 && this.shift === 0 && this.base.hasSurface) {
      const origin = this.base.surfacePoint.clone().addScaledVector(ang.depth, this.press / 1000);
      this.lat.copy(ang.lat);
      this.beam.copy(ang.depth);
      return { origin, lat: ang.lat, depth: ang.depth, elev: ang.elev, ...ext };
    }

    const refPt = this.base.hasSurface ? this.base.surfacePoint : this.base.anchor;
    const p = refPt.clone().addScaledVector(baseElev, this.slide / 1000).addScaledVector(this.base.lat, this.shift / 1000);
    let hit: THREE.Intersection | null = null;
    let usedDir = this.base.beam.clone().normalize();

    if (skin) {
      const rayBack = 0.22;
      const rc = new THREE.Raycaster(p.clone().addScaledVector(usedDir, -rayBack), usedDir, 0, 0.55);
      const hits = rc.intersectObject(skin, true);
      if (hits.length) {
        let best = hits[0];
        let bestDist = Math.abs(hits[0].distance - rayBack);
        for (let i = 1; i < hits.length; i++) {
          const d = Math.abs(hits[i].distance - rayBack);
          if (d < bestDist) {
            best = hits[i];
            bestDist = d;
          }
        }
        hit = best;
      } else {
        const outXZ = new THREE.Vector3(p.x - this.podCenter.x, 0, p.z - this.podCenter.z);
        if (outXZ.lengthSq() > 1e-6) {
          outXZ.normalize();
          const inDir = outXZ.clone().negate();
          const rc2 = new THREE.Raycaster(p.clone().addScaledVector(outXZ, 0.25), inDir, 0, 0.5);
          const hits2 = rc2.intersectObject(skin, true);
          if (hits2.length) { hit = hits2[0]; usedDir = inDir; }
        }
      }
    }

    let origin: THREE.Vector3;
    if (hit) {
      if (!this.base.hasSurface && this.slide === 0 && this.shift === 0) {
        this.base.surfacePoint.copy(hit.point);
        this.base.hasSurface = true;
      }
      const dist = Math.hypot(this.slide, this.shift);
      if (dist > 15) {
        const nOut = smoothSkinNormal(hit, usedDir);
        const surfBeam = nOut.clone().negate();
        const t = THREE.MathUtils.clamp((dist - 15) / 30, 0, 1);
        const blend = t * t * (3 - 2 * t);
        const adaptedBeam = this.base.beam.clone().lerp(surfBeam, blend).normalize();
        const q = new THREE.Quaternion().setFromUnitVectors(this.base.beam, adaptedBeam);
        const adaptedLat = this.base.lat.clone().applyQuaternion(q);
        adaptedLat.addScaledVector(adaptedBeam, -adaptedLat.dot(adaptedBeam)).normalize();
        ang = this.applyAngles(adaptedLat, adaptedBeam);
      }
      origin = hit.point.clone().addScaledVector(ang.depth, this.press / 1000);
    } else {
      origin = p.clone().addScaledVector(ang.depth, this.base.hasSurface ? this.press / 1000 : -0.035);
    }
    this.lat.copy(ang.lat);
    this.beam.copy(ang.depth);
    return { origin, lat: ang.lat, depth: ang.depth, elev: ang.elev, ...ext };
  }
}

/** Transducer 3D model: convex C5-2, linear L12-5, or compact hockey-stick L15-7. */
export function buildProbe(spec: ProbeSpec): THREE.Group {
  const g = new THREE.Group();
  const shell = new THREE.MeshPhysicalMaterial({ color: '#e9ecef', roughness: 0.32, clearcoat: 0.8, clearcoatRoughness: 0.2 });
  const grip = new THREE.MeshPhysicalMaterial({ color: '#9aa3ad', roughness: 0.55 });
  const lens = new THREE.MeshPhysicalMaterial({ color: '#2b3036', roughness: 0.4, clearcoat: 1 });
  const marker = new THREE.MeshStandardMaterial({ color: '#ff7a1a', emissive: '#ff5a00', emissiveIntensity: 0.6 });
  const ringMat = new THREE.MeshStandardMaterial({
    color: '#ff8a3d', emissive: '#ff6a1a', emissiveIntensity: 0.25, transparent: true, opacity: 0.38, roughness: 0.3,
  });
  const contactMat = new THREE.MeshBasicMaterial({
    color: '#ff8a3d', transparent: true, opacity: 0.5, side: THREE.DoubleSide, depthWrite: false,
  });

  const isCompact = spec.kind === 'linear' && spec.width < 0.04;
  const W = spec.kind === 'convex' ? 0.052 : isCompact ? 0.032 : 0.044;
  const T = spec.kind === 'convex' ? 0.020 : isCompact ? 0.011 : 0.014;
  if (spec.kind === 'convex') {
    const r = spec.radius;
    const geo = new THREE.CylinderGeometry(r, r, T * 0.92, 64, 1, false, -spec.thetaMax * 0.85, spec.thetaMax * 1.7);
    geo.rotateX(Math.PI / 2);
    const m = new THREE.Mesh(geo, lens);
    m.position.set(0, r - 0.0005, 0);
    m.rotation.z = Math.PI;
    g.add(m);
  } else {
    const m = new THREE.Mesh(new RoundedBoxGeometry(W * 0.9, 0.004, T * 0.9, 3, 0.0015), lens);
    m.position.y = 0.002; g.add(m);
  }
  const head = new THREE.Mesh(new RoundedBoxGeometry(W, isCompact ? 0.020 : 0.026, T, 6, 0.005), shell);
  head.position.y = isCompact ? 0.013 : 0.017; g.add(head);
  const neck = new THREE.Mesh(new RoundedBoxGeometry(W * 0.62, isCompact ? 0.022 : 0.03, T * 0.92, 6, 0.006), shell);
  neck.position.y = isCompact ? 0.032 : 0.042; g.add(neck);
  const handle = new THREE.Mesh(new RoundedBoxGeometry(W * 0.54, isCompact ? 0.048 : 0.06, T * 0.95, 6, 0.007), grip);
  handle.position.y = isCompact ? 0.064 : 0.084; g.add(handle);
  const tail = new THREE.Mesh(new THREE.CylinderGeometry(0.004, 0.0055, 0.018, 24), shell);
  tail.position.y = isCompact ? 0.095 : 0.122; g.add(tail);
  const c0 = isCompact ? 0.10 : 0.13;
  const cable = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, c0, 0), new THREE.Vector3(0, c0 + 0.04, 0.01), new THREE.Vector3(0.02, c0 + 0.09, 0.04), new THREE.Vector3(0.05, c0 + 0.13, 0.10),
  ]), 36, 0.0025, 12, false), grip);
  g.add(cable);
  const dot = new THREE.Mesh(new THREE.SphereGeometry(isCompact ? 0.0020 : 0.0024, 16, 12), marker);
  dot.position.set(-W / 2 - 0.0006, isCompact ? 0.015 : 0.02, 0); g.add(dot);

  const ring = new THREE.Mesh(new THREE.TorusGeometry(isCompact ? 0.012 : 0.016, 0.0013, 12, 36), ringMat);
  ring.name = 'probeRing';
  ring.rotation.x = Math.PI / 2;
  ring.scale.set(1.15, 0.65, 1);
  ring.position.y = isCompact ? 0.024 : 0.032;
  g.add(ring);

  const cRing = new THREE.Mesh(new THREE.RingGeometry(isCompact ? 0.015 : 0.020, isCompact ? 0.0175 : 0.0225, 36), contactMat);
  cRing.name = 'contactRing';
  cRing.rotation.x = -Math.PI / 2;
  cRing.scale.set(spec.kind === 'convex' ? 1.18 : 1.0, spec.kind === 'convex' ? 0.52 : 0.40, 1);
  cRing.position.y = 0.0005;
  g.add(cRing);

  g.traverse((o) => {
    if ((o as THREE.Mesh).isMesh && o.name !== 'probeRing' && o.name !== 'contactRing') {
      o.castShadow = true;
    }
  });
  return g;
}

/** Place probe group so its face sits on the skin contact with axes (lat, -beam, elev). */
export function placeProbe(g: THREE.Group, f: PlaneFrame) {
  const y = f.depth.clone().negate();
  const m = new THREE.Matrix4().makeBasis(f.lat, y, f.elev).setPosition(f.origin);
  g.matrix.copy(m);
  g.matrixAutoUpdate = false;
  g.matrixWorldNeedsUpdate = true;
}
