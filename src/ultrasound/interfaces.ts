/**
 * Acoustic interface Fresnel reflection, angular roughness/specular falloff,
 * transmission loss, and thin-fascia layer response (v4.0).
 */

/** Fresnel pressure reflection coefficient R_p = (Z2 - Z1) / (Z2 + Z1). */
export function fresnelPressureReflection(z1MRayl: number, z2MRayl: number): number {
  const denom = Math.max(z1MRayl + z2MRayl, 1e-6);
  return (z2MRayl - z1MRayl) / denom;
}

/** Fresnel intensity reflection coefficient R_I = ((Z2 - Z1) / (Z2 + Z1))^2. */
export function fresnelIntensityReflection(z1MRayl: number, z2MRayl: number): number {
  const rp = fresnelPressureReflection(z1MRayl, z2MRayl);
  return rp * rp;
}

/** Fresnel intensity transmission coefficient T_I = 4 Z1 Z2 / (Z1 + Z2)^2. */
export function fresnelIntensityTransmission(z1MRayl: number, z2MRayl: number): number {
  return Math.max(0, 1 - fresnelIntensityReflection(z1MRayl, z2MRayl));
}

/**
 * Specular angular response blending rough-surface diffuse component with
 * directional specular lobe |cos(theta)|^alpha.
 */
export function specularDirectionalFactor(
  cosIncidence: number,
  diffuseFraction: number,
  specExponent: number,
): number {
  const absCos = Math.min(1, Math.max(0, Math.abs(cosIncidence)));
  const d = Math.min(1, Math.max(0, diffuseFraction));
  const lobe = Math.pow(absCos, Math.max(0.5, specExponent));
  return d + (1 - d) * lobe;
}

/**
 * Evaluate boundary specular amplitude and transmission loss (dB) matching
 * the physical boundary model in `SCATTER_FS`.
 */
export function evaluateInterfaceBoundary(params: {
  z1MRayl: number;
  z2MRayl: number;
  cosIncidence: number;
  boundaryGain: number;
  diffuseFraction: number;
  specExponent: number;
  interfaceGain?: number;
}): {
  pressureRefl: number;
  intensityRefl: number;
  echoAmplitude: number;
  transmissionLossDb: number;
} {
  const {
    z1MRayl, z2MRayl, cosIncidence, boundaryGain, diffuseFraction, specExponent,
    interfaceGain = 1.0,
  } = params;

  const rp = Math.abs(fresnelPressureReflection(z1MRayl, z2MRayl));
  const rInt = rp * rp;
  const absCos = Math.min(1, Math.max(0, Math.abs(cosIncidence)));
  const ang = specularDirectionalFactor(absCos, diffuseFraction, specExponent);
  const echoAmplitude = rp * Math.max(absCos, 0.025) * ang * boundaryGain * interfaceGain;
  const transmissionLossDb = Math.min(
    28.0,
    Math.max(0.0, (-20 * Math.log10(Math.max(1 - rInt, 1e-4)))),
  );
  return {
    pressureRefl: rp,
    intensityRefl: rInt,
    echoAmplitude,
    transmissionLossDb,
  };
}

/**
 * Exact acoustic 3-layer thin-fascia / pleura reflection & transmission magnitude
 * (sub-voxel membrane thickness `thicknessM` embedded in `zHost`).
 */
export function thinFasciaLayerResponse(params: {
  zHostMRayl: number;
  zLayerMRayl: number;
  thicknessM: number;
  freqMHz: number;
  cosIncidence: number;
  layerSpeedM_s?: number;
}): { reflectionMag: number; transmissionMag: number } {
  const {
    zHostMRayl, zLayerMRayl, thicknessM, freqMHz, cosIncidence,
    layerSpeedM_s = 1620,
  } = params;
  const cosT = Math.max(0.05, Math.min(1, Math.abs(cosIncidence)));
  const kd = (2 * Math.PI * (freqMHz * 1e6) * Math.max(0, thicknessM) * cosT) / layerSpeedM_s;
  const sinKd = Math.sin(kd);
  const cosKd = Math.cos(kd);
  const rRatio = zLayerMRayl / Math.max(zHostMRayl, 1e-4);
  const invRatio = zHostMRayl / Math.max(zLayerMRayl, 1e-4);
  const num = Math.abs((rRatio - invRatio) * sinKd);
  const denRe = 2 * cosKd;
  const denIm = (rRatio + invRatio) * sinKd;
  const den = Math.hypot(denRe, denIm);
  const refl = Math.min(1, num / Math.max(den, 1e-6));
  const trans = Math.sqrt(Math.max(0, 1 - refl * refl));
  return { reflectionMag: refl, transmissionMag: trans };
}
