import type { CoordinateFrameId, QuatTuple, Vec3Tuple } from './coordinateFrames';
import type { PhysiologicalPhase } from './simulationClock';
import type { DbPerCmMHz, Decibels, Megahertz, Metres, Milliseconds, RaylsMKS_MRayl } from './units';

export const SCHEMA_VERSION = '4.0.0' as const;

export type BodyRegionId = 'head_face' | 'neck_bp' | 'thorax_abd' | 'spine_pain' | 'hip' | 'lower_limb' | 'upper_limb';
export type BodyLaterality = 'right' | 'left';
export type ProbeKind = 'convex' | 'linear' | 'hockey';
export type QualityTier = 'compat' | 'standard' | 'high' | 'research';
export type VisualStyle = 'atlas' | 'dissection' | 'clinical';

export type SonoPrimitiveType = 'volumetric_solid' | 'acoustic_sheet' | 'analytic_tube' | 'layered_organ';
export type VesselKind = 'none' | 'artery' | 'vein';

export const PRIMITIVE_CODE: Record<SonoPrimitiveType, number> = {
  volumetric_solid: 0,
  acoustic_sheet: 1,
  analytic_tube: 2,
  layered_organ: 3,
};

export const VESSEL_KIND_CODE: Record<VesselKind, number> = {
  none: 0,
  artery: 1,
  vein: 2,
};

export type TrackingState =
  | 'UNINITIALISED'
  | 'CALIBRATING'
  | 'TRACKED'
  | 'DEGRADED'
  | 'PREDICTED'
  | 'HELD'
  | 'LOST'
  | 'REACQUIRING';

export type ContactState =
  | 'FREE_SPACE'
  | 'INITIAL_CONTACT'
  | 'PARTIAL_CONTACT'
  | 'FULL_CONTACT'
  | 'LIFT_OFF';

export type StructureVisibilityClass =
  | 'central_plane_visible'
  | 'elevational_partial'
  | 'acoustically_obscured'
  | 'nearby_context';

export type ValidationStatus =
  | 'z_anatomy_measured'
  | 'reconstructed_from_references'
  | 'procedural_sheet'
  | 'pending_clinical_review'
  | 'verified_synthetic';

export interface ProbePoseSnapshot {
  timestampMs: Milliseconds;
  frame: CoordinateFrameId;
  positionM: Vec3Tuple;
  orientation: QuatTuple;
  contactPointM: Vec3Tuple;
  beamDirection: Vec3Tuple;
  lateralDirection: Vec3Tuple;
  elevationDirection: Vec3Tuple;
  contactDisplacementM: Metres;
  trackingConfidence: number; // [0..1]
}

export interface AcousticSample {
  tissueId: number;
  acousticImpedance: RaylsMKS_MRayl;
  soundSpeed: number;          // m/s
  attenuation: DbPerCmMHz;     // dB / (cm * MHz)
  backscatter: number;
  fibreOrientation: Vec3Tuple;
  fibreDispersion: number;
  collagenDensity: number;
  boundaryNormal: Vec3Tuple;
  boundaryDistanceM: Metres;
}

export interface TransducerProfile {
  id: ProbeKind;
  label: string;
  centreFrequencyMHz: Megahertz;
  fractionalBandwidth: number;
  elementPitchM: Metres;
  elementCount: number;
  apertureWidthM: Metres;
  radiusOfCurvatureM: Metres;
  sectorHalfAngleRad: number;
  transmitFocusM: Metres;
  receiveFNumber: number;
  elevationFocusM: Metres;
  elevationApertureM: Metres;
  pulseCycles: number;
  steeringAnglesDeg: number[];
  apodisation: 'hann' | 'hamming' | 'tukey';
  dynamicRangeDb: Decibels;
  defaultDepthM: Metres;
}

export interface ContactMetrics {
  state: ContactState;
  contactAreaFrac: number;     // [0..1]
  couplingQuality: number;     // [0..1]
  indentationM: Metres;        // explicitly geometric displacement, never Newtons
  heelToeAngleDeg: number;
  tangentialSlideM: Metres;
  leftContactFrac: number;
  rightContactFrac: number;
}

export interface SimulationFrame {
  schemaVersion: typeof SCHEMA_VERSION;
  frameId: number;
  timestampMs: Milliseconds;
  anatomyRevision: number;
  regionId: BodyRegionId;
  side: BodyLaterality;
  presetId: string;
  tissueTableRevision: number;
  tissueTableHash: string;
  calibrationRevision: number;
  pose: ProbePoseSnapshot;
  contact: ContactMetrics;
  trackingState: TrackingState;
  deformationRevision: number;
  transducerProfile: TransducerProfile;
  physiologicalPhase: PhysiologicalPhase;
  visualStyle: VisualStyle;
  qualityTier: QualityTier;
  randomSeed: number;
}

export type TrackingSourceId =
  | 'manual_ui'
  | 'phone_imu'
  | 'phone_webxr'
  | 'phone_aruco_tag'
  | 'webcam_aruco'
  | 'webcam_body_pose'
  | 'replay';

export interface TrackingMeasurement {
  schemaVersion: typeof SCHEMA_VERSION;
  source: TrackingSourceId;
  sessionId: string;
  sequence: number;
  captureTimestampMs: Milliseconds;
  receiveTimestampMs: Milliseconds;
  clockOffsetMs?: number;
  frameId: CoordinateFrameId;
  positionM?: Vec3Tuple;
  orientation?: QuatTuple;
  axesObserved: { position: boolean; orientation: boolean; depth: boolean };
  covariance?: number[]; // optional diagonal [px,py,pz,rx,ry,rz]
  quality: number;       // [0..1]
  status: 'ok' | 'degraded' | 'inferred' | 'emulated' | 'stale';
  calibrationRevision: number;
  provenance: 'measured' | 'inferred' | 'emulated';
}

export type ProvenanceKind = 'measured' | 'inferred' | 'emulated' | 'unavailable';

export interface CapabilityEntry {
  available: boolean;
  provenance: ProvenanceKind;
  detail: string;
}

export interface CapabilityReport {
  timestampMs: Milliseconds;
  secureContext: boolean;
  webgl2: CapabilityEntry;
  gpuTimerQuery: CapabilityEntry;
  webgpu: CapabilityEntry;
  webcamVideo: CapabilityEntry;
  bodyLandmarker: CapabilityEntry;
  phoneOrientation: CapabilityEntry;
  webxrPose: CapabilityEntry;
  webxrImageTracking: CapabilityEntry;
  depthSensing: CapabilityEntry; // explicitly distinguishes ToF/depth from WebXR 6-DoF pose
  broadcastChannel: CapabilityEntry;
  serviceWorker: CapabilityEntry;
}
