/**
 * Optional constrained ML appearance refinement interface (Section 12 of v4.0 architecture).
 *
 * Strictly bounded by physics invariants:
 * - Disabled by default (`enabled: false`, `status: 'no_licensed_corpus_loaded'`).
 * - May NEVER synthesize missing anatomy, suppress bone/air acoustic drop-outs,
 *   modify label maps, or hallucinate boundaries.
 * - Restricted to bounded residual appearance adjustment (`|deltaDb| <= maxResidualDb`).
 */

export type AppearanceAdapterStatus =
  | 'no_licensed_corpus_loaded'
  | 'ready'
  | 'disabled_by_policy';

export interface AppearanceAdapterMetadata {
  readonly adapterId: string;
  readonly version: string;
  readonly enabled: boolean;
  readonly status: AppearanceAdapterStatus;
  readonly maxResidualDb: number;
  readonly allowStructuralHallucination: false;
  readonly preserveLabels: true;
  readonly corpusLicenseTag: string | null;
}

export interface AppearanceResidualInput {
  readonly width: number;
  readonly height: number;
  readonly envelope: Float32Array;
  readonly tissueIds: Uint16Array;
  readonly shadowMask?: Float32Array;
}

export interface ConstrainedAppearanceAdapter {
  readonly metadata: AppearanceAdapterMetadata;
  applyBoundedResidual(input: AppearanceResidualInput): Float32Array;
}

export const DEFAULT_APPEARANCE_ADAPTER_METADATA: AppearanceAdapterMetadata = Object.freeze({
  adapterId: 'sonobody-constrained-residual-v4',
  version: '4.0.0',
  enabled: false,
  status: 'no_licensed_corpus_loaded',
  maxResidualDb: 3.0,
  allowStructuralHallucination: false,
  preserveLabels: true,
  corpusLicenseTag: null,
});

export const NO_OP_APPEARANCE_ADAPTER: ConstrainedAppearanceAdapter = Object.freeze({
  metadata: DEFAULT_APPEARANCE_ADAPTER_METADATA,
  applyBoundedResidual(input: AppearanceResidualInput): Float32Array {
    // Pass-through: returns an independent copy of the physical RF envelope without alteration.
    return new Float32Array(input.envelope);
  },
});
