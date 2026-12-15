import type { CapabilityReport } from './contracts';

/**
 * Runtime hardware & browser capability probe.
 * Explicitly separates WebXR local 6-DoF pose tracking from true depth-sensing
 * (ToF / ARCore Depth API) so unobserved depth is never mislabeled as ToF.
 */
export async function probeCapabilities(glCanvas?: HTMLCanvasElement | null): Promise<CapabilityReport> {
  const nav = typeof navigator !== 'undefined' ? navigator : ({} as any);
  const win = typeof window !== 'undefined' ? window : ({} as any);
  const secure = typeof win.isSecureContext === 'boolean' ? win.isSecureContext : false;

  let hasWebgl2 = false;
  let hasTimerQuery = false;
  let glDetail = 'no canvas checked';
  if (glCanvas) {
    const gl = glCanvas.getContext('webgl2') as WebGL2RenderingContext | null;
    if (gl) {
      hasWebgl2 = true;
      const ext = gl.getExtension('EXT_disjoint_timer_query_webgl2');
      hasTimerQuery = !!ext;
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      const rend = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
      glDetail = String(rend || 'WebGL2');
    } else {
      glDetail = 'WebGL2 context unavailable';
    }
  }

  let hasWebgpu = false;
  let webgpuDetail = 'navigator.gpu unavailable';
  if (nav.gpu && typeof nav.gpu.requestAdapter === 'function') {
    try {
      const adp = await nav.gpu.requestAdapter();
      hasWebgpu = !!adp;
      webgpuDetail = adp ? 'WebGPU adapter available (optional research path)' : 'requestAdapter returned null';
    } catch {
      webgpuDetail = 'WebGPU probe threw';
    }
  }

  let xrPoseAvail = false;
  let xrPoseDetail = secure ? 'navigator.xr missing' : 'requires HTTPS secure context';
  if (nav.xr && typeof nav.xr.isSessionSupported === 'function') {
    try {
      xrPoseAvail = await nav.xr.isSessionSupported('immersive-ar');
      xrPoseDetail = xrPoseAvail
        ? 'immersive-ar local reference-space 6-DoF pose supported (VIO, not raw ToF depth)'
        : 'immersive-ar not supported on this browser/device';
    } catch {
      xrPoseDetail = 'immersive-ar check failed';
    }
  }

  const hasMedia = !!(nav.mediaDevices && typeof nav.mediaDevices.getUserMedia === 'function');
  const hasOri = 'RelativeOrientationSensor' in win || 'DeviceOrientationEvent' in win;

  return {
    timestampMs: typeof performance !== 'undefined' ? performance.now() : Date.now(),
    secureContext: secure,
    webgl2: { available: hasWebgl2, provenance: hasWebgl2 ? 'measured' : 'unavailable', detail: glDetail },
    gpuTimerQuery: {
      available: hasTimerQuery,
      provenance: hasTimerQuery ? 'measured' : 'unavailable',
      detail: hasTimerQuery ? 'EXT_disjoint_timer_query_webgl2 active' : 'CPU wall timing fallback',
    },
    webgpu: { available: hasWebgpu, provenance: hasWebgpu ? 'measured' : 'unavailable', detail: webgpuDetail },
    webcamVideo: {
      available: hasMedia,
      provenance: hasMedia ? 'measured' : 'unavailable',
      detail: hasMedia ? 'getUserMedia available (device intrinsics require calibration)' : 'camera unavailable or insecure origin',
    },
    bodyLandmarker: {
      available: typeof Worker !== 'undefined' && hasMedia,
      provenance: 'inferred',
      detail: 'MediaPipe PoseLandmarker + biomechanical priors (inferred subject frame)',
    },
    phoneOrientation: {
      available: hasOri,
      provenance: hasOri ? 'measured' : 'unavailable',
      detail: 'RelativeOrientationSensor' in win
        ? 'RelativeOrientationSensor IMU'
        : ('DeviceOrientationEvent' in win ? 'DeviceOrientationEvent gyro' : 'no IMU API'),
    },
    webxrPose: { available: xrPoseAvail, provenance: xrPoseAvail ? 'measured' : 'unavailable', detail: xrPoseDetail },
    webxrImageTracking: {
      available: xrPoseAvail,
      provenance: xrPoseAvail ? 'measured' : 'unavailable',
      detail: xrPoseAvail ? 'optional WebXR image-tracking (verified at session start)' : 'unavailable',
    },
    depthSensing: {
      available: false,
      provenance: 'unavailable',
      detail: 'Browser WebXR depth-sensing not active; landmark distance comes from WebXR 6-DoF pose or ArUco PnP, not hardware ToF depth',
    },
    broadcastChannel: {
      available: typeof BroadcastChannel !== 'undefined',
      provenance: typeof BroadcastChannel !== 'undefined' ? 'measured' : 'unavailable',
      detail: typeof BroadcastChannel !== 'undefined' ? 'same-origin BroadcastChannel' : 'unavailable',
    },
    serviceWorker: {
      available: 'serviceWorker' in nav,
      provenance: 'serviceWorker' in nav ? 'measured' : 'unavailable',
      detail: 'serviceWorker' in nav ? 'ServiceWorker API available' : 'unavailable (file:// standalone uses inline bundle)',
    },
  };
}
