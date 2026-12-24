/**
 * Optional local-only clinical reference overlay for side-by-side / blended visual comparison.
 * - Default OFF, zero visual clutter when OFF, zero bundled third-party images.
 * - Uses FileReader strictly in-browser; files never leave the device.
 * - Supports 1..4 landmark anchor pairs:
 *   1 pair = translation, 2 pairs = similarity, 3 pairs = exact 2D affine, 4 pairs = least-squares 2D affine.
 */

export type RefOverlayMode = 'off' | 'blend' | 'side-by-side';

export interface RefPoint {
  x: number;
  y: number;
}

export interface RefAnchorPair {
  ref: RefPoint; // Natural image pixel coordinates [0..imgW, 0..imgH]
  sim: RefPoint; // Normalized panel coordinates [0..1, 0..1] inside #viewUS
}

/** 2D affine transform mapping (rx, ry) -> (a*rx + b*ry + tx, c*rx + d*ry + ty). */
export interface RefAffineMatrix {
  a: number;
  b: number;
  c: number;
  d: number;
  tx: number;
  ty: number;
}

export interface RefOverlayOptions {
  drawerParent: HTMLElement | null;
  usPanel: HTMLElement;
}

export interface RefOverlayController {
  getMode(): RefOverlayMode;
  setMode(mode: RefOverlayMode): void;
  getAnchors(): RefAnchorPair[];
  resetAnchors(): void;
  isPlacingAnchors(): boolean;
  handleSimPointerDown(e: PointerEvent): boolean;
  resize(): void;
  dispose(): void;
}

const MAX_ANCHORS = 4;

/** Solve a 3x3 linear system A*x = b via Gaussian elimination with partial pivoting. */
function solve3x3(A: number[][], b: number[]): number[] | null {
  const M = [
    [A[0][0], A[0][1], A[0][2], b[0]],
    [A[1][0], A[1][1], A[1][2], b[1]],
    [A[2][0], A[2][1], A[2][2], b[2]],
  ];
  for (let col = 0; col < 3; col++) {
    let pivot = col;
    let best = Math.abs(M[col][col]);
    for (let r = col + 1; r < 3; r++) {
      const v = Math.abs(M[r][col]);
      if (v > best) { best = v; pivot = r; }
    }
    if (best < 1e-10) return null;
    if (pivot !== col) {
      const tmp = M[col];
      M[col] = M[pivot];
      M[pivot] = tmp;
    }
    const diag = M[col][col];
    for (let c = col; c < 4; c++) M[col][c] /= diag;
    for (let r = 0; r < 3; r++) {
      if (r === col) continue;
      const f = M[r][col];
      for (let c = col; c < 4; c++) M[r][c] -= f * M[col][c];
    }
  }
  return [M[0][3], M[1][3], M[2][3]];
}

/**
 * Compute default contain-fit affine transform from reference natural pixels into target rect (W x H).
 */
export function computeFitMatrix(
  imgW: number,
  imgH: number,
  targetW: number,
  targetH: number,
  padTop = 44,
  padBot = 48,
): RefAffineMatrix {
  const availW = Math.max(16, targetW - 24);
  const availH = Math.max(16, targetH - padTop - padBot);
  const s = Math.min(availW / Math.max(1, imgW), availH / Math.max(1, imgH));
  const dw = imgW * s;
  const dh = imgH * s;
  return {
    a: s,
    b: 0,
    c: 0,
    d: s,
    tx: (targetW - dw) * 0.5,
    ty: padTop + (availH - dh) * 0.5,
  };
}

/**
 * Compute 2D affine least-squares alignment from ref natural pixel coordinates to sim CSS pixel coordinates.
 * Falls back gracefully for 0, 1, 2 pairs or collinear triples.
 */
export function computeAffineTransform(
  pairs: readonly RefAnchorPair[],
  imgW: number,
  imgH: number,
  targetW: number,
  targetH: number,
): RefAffineMatrix {
  if (pairs.length === 0) return computeFitMatrix(imgW, imgH, targetW, targetH);

  const pts = pairs.map((p) => ({
    rx: p.ref.x,
    ry: p.ref.y,
    sx: p.sim.x * targetW,
    sy: p.sim.y * targetH,
  }));

  if (pts.length === 1) {
    const fit = computeFitMatrix(imgW, imgH, targetW, targetH);
    return {
      ...fit,
      tx: pts[0].sx - fit.a * pts[0].rx,
      ty: pts[0].sy - fit.d * pts[0].ry,
    };
  }

  if (pts.length === 2) {
    const drx = pts[1].rx - pts[0].rx;
    const dry = pts[1].ry - pts[0].ry;
    const dsx = pts[1].sx - pts[0].sx;
    const dsy = pts[1].sy - pts[0].sy;
    const denom = drx * drx + dry * dry;
    if (denom < 1e-6) return computeFitMatrix(imgW, imgH, targetW, targetH);
    const a = (drx * dsx + dry * dsy) / denom;
    const c = (drx * dsy - dry * dsx) / denom;
    const b = -c;
    const d = a;
    return {
      a,
      b,
      c,
      d,
      tx: pts[0].sx - (a * pts[0].rx + b * pts[0].ry),
      ty: pts[0].sy - (c * pts[0].rx + d * pts[0].ry),
    };
  }

  // Normal equations (A^T A) * theta = A^T b for >= 3 pairs (exact for 3, OLS for 4)
  const AtA = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ];
  const AtSx = [0, 0, 0];
  const AtSy = [0, 0, 0];
  for (const p of pts) {
    const row = [p.rx, p.ry, 1];
    for (let i = 0; i < 3; i++) {
      for (let j = 0; j < 3; j++) AtA[i][j] += row[i] * row[j];
      AtSx[i] += row[i] * p.sx;
      AtSy[i] += row[i] * p.sy;
    }
  }
  const px = solve3x3(AtA, AtSx);
  const py = solve3x3(AtA, AtSy);
  if (!px || !py) {
    return computeAffineTransform(pairs.slice(0, 2), imgW, imgH, targetW, targetH);
  }
  const det = px[0] * py[1] - px[1] * py[0];
  if (!Number.isFinite(det) || Math.abs(det) < 1e-8) {
    return computeAffineTransform(pairs.slice(0, 2), imgW, imgH, targetW, targetH);
  }
  return { a: px[0], b: px[1], tx: px[2], c: py[0], d: py[1], ty: py[2] };
}

export function createRefOverlayController(opts: RefOverlayOptions): RefOverlayController {
  const { drawerParent, usPanel } = opts;

  let mode: RefOverlayMode = 'off';
  let opacity = 0.5;
  let refImg: HTMLImageElement | null = null;
  let refName = '';
  let anchors: RefAnchorPair[] = [];
  let placing = false;
  let pendingRef: RefPoint | null = null;
  let disposed = false;

  // Overlay DOM inside #viewUS (hidden whenever mode === 'off')
  const blendCanvas = document.createElement('canvas');
  blendCanvas.className = 'ref-ovl-blend';
  blendCanvas.hidden = true;
  usPanel.insertBefore(blendCanvas, usPanel.firstChild);

  const pinCanvas = document.createElement('canvas');
  pinCanvas.className = 'ref-ovl-pins';
  pinCanvas.hidden = true;
  usPanel.appendChild(pinCanvas);

  const sbsPane = document.createElement('div');
  sbsPane.className = 'ref-ovl-sbs';
  sbsPane.hidden = true;
  const sbsTag = document.createElement('div');
  sbsTag.className = 'ref-ovl-sbs-tag';
  sbsTag.textContent = 'REF (local)';
  const sbsCanvas = document.createElement('canvas');
  sbsCanvas.className = 'ref-ovl-sbs-canvas';
  sbsPane.append(sbsTag, sbsCanvas);
  usPanel.appendChild(sbsPane);

  // Drawer UI elements inside #physicsGrp
  let detailsEl: HTMLDetailsElement | null = null;
  let statusEl: HTMLElement | null = null;
  let fileLabelEl: HTMLElement | null = null;
  let clearBtn: HTMLButtonElement | null = null;
  let modeBtns: Record<RefOverlayMode, HTMLButtonElement> | null = null;
  let opacityInput: HTMLInputElement | null = null;
  let opacityOut: HTMLOutputElement | null = null;
  let placeBtn: HTMLButtonElement | null = null;
  let resetBtn: HTMLButtonElement | null = null;
  let pairCountEl: HTMLElement | null = null;
  let thumbWrap: HTMLElement | null = null;
  let thumbCanvas: HTMLCanvasElement | null = null;
  let dropZone: HTMLElement | null = null;
  let fileInput: HTMLInputElement | null = null;

  function drawPinsOnCanvas(
    ctx: CanvasRenderingContext2D,
    pts: readonly RefPoint[],
    pending: RefPoint | null,
    color: string,
    toPx: (p: RefPoint) => { x: number; y: number },
  ) {
    ctx.save();
    ctx.font = '700 10px Inter, system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let i = 0; i < pts.length; i++) {
      const q = toPx(pts[i]);
      ctx.beginPath();
      ctx.arc(q.x, q.y, 7.5, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(10, 14, 20, 0.85)';
      ctx.fill();
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = color;
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.fillText(String(i + 1), q.x, q.y + 0.5);
    }
    if (pending) {
      const q = toPx(pending);
      ctx.beginPath();
      ctx.arc(q.x, q.y, 8, 0, Math.PI * 2);
      ctx.strokeStyle = '#ffcf5c';
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.fillStyle = '#ffcf5c';
      ctx.fillText(String(pts.length + 1), q.x, q.y + 0.5);
    }
    ctx.restore();
  }

  function getImageRectInCanvas(imgW: number, imgH: number, cw: number, ch: number) {
    const s = Math.min(Math.max(1, cw - 8) / Math.max(1, imgW), Math.max(1, ch - 8) / Math.max(1, imgH));
    const dw = imgW * s;
    const dh = imgH * s;
    return { x: (cw - dw) * 0.5, y: (ch - dh) * 0.5, w: dw, h: dh, s };
  }

  function renderRefCanvasWithPins(canvas: HTMLCanvasElement, cssW: number, cssH: number) {
    if (!refImg || cssW <= 0 || cssH <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const pw = Math.max(1, Math.round(cssW * dpr));
    const ph = Math.max(1, Math.round(cssH * dpr));
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);
    const r = getImageRectInCanvas(refImg.naturalWidth, refImg.naturalHeight, cssW, cssH);
    ctx.globalAlpha = mode === 'side-by-side' ? Math.max(0.15, opacity) : 1;
    ctx.drawImage(refImg, r.x, r.y, r.w, r.h);
    ctx.globalAlpha = 1;
    if (placing || anchors.length > 0) {
      drawPinsOnCanvas(
        ctx,
        anchors.map((a) => a.ref),
        pendingRef,
        '#49b6ff',
        (p) => ({ x: r.x + p.x * r.s, y: r.y + p.y * r.s }),
      );
    }
  }

  function render() {
    if (disposed) return;
    const active = mode !== 'off' && refImg !== null;
    blendCanvas.hidden = !(active && mode === 'blend');
    sbsPane.hidden = !(active && mode === 'side-by-side');
    pinCanvas.hidden = !(active && (placing || anchors.length > 0));
    usPanel.classList.toggle('ref-placing', active && placing && pendingRef !== null);

    if (thumbWrap) {
      thumbWrap.hidden = !(refImg !== null && placing && mode !== 'side-by-side');
    }

    if (!active || !refImg) return;

    const rect = usPanel.getBoundingClientRect();
    const W = Math.max(1, rect.width);
    const H = Math.max(1, rect.height);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    if (mode === 'blend') {
      const pw = Math.round(W * dpr);
      const ph = Math.round(H * dpr);
      if (blendCanvas.width !== pw || blendCanvas.height !== ph) {
        blendCanvas.width = pw;
        blendCanvas.height = ph;
      }
      const ctx = blendCanvas.getContext('2d');
      if (ctx) {
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, W, H);
        const m = computeAffineTransform(anchors, refImg.naturalWidth, refImg.naturalHeight, W, H);
        ctx.save();
        ctx.globalAlpha = opacity;
        ctx.transform(m.a, m.c, m.b, m.d, m.tx, m.ty);
        ctx.drawImage(refImg, 0, 0);
        ctx.restore();
      }
      if (placing && thumbCanvas) {
        const tr = thumbCanvas.getBoundingClientRect();
        renderRefCanvasWithPins(thumbCanvas, tr.width || 240, tr.height || 140);
      }
    } else if (mode === 'side-by-side') {
      const sr = sbsCanvas.getBoundingClientRect();
      renderRefCanvasWithPins(sbsCanvas, sr.width || Math.max(100, W * 0.5 - 16), sr.height || Math.max(100, H - 104));
    }

    if (!pinCanvas.hidden) {
      const pw = Math.round(W * dpr);
      const ph = Math.round(H * dpr);
      if (pinCanvas.width !== pw || pinCanvas.height !== ph) {
        pinCanvas.width = pw;
        pinCanvas.height = ph;
      }
      const ctx = pinCanvas.getContext('2d');
      if (ctx) {
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, W, H);
        drawPinsOnCanvas(
          ctx,
          anchors.map((a) => a.sim),
          null,
          '#ff8a3d',
          (p) => ({ x: p.x * W, y: p.y * H }),
        );
      }
    }
  }

  function syncUI() {
    if (modeBtns) {
      (Object.keys(modeBtns) as RefOverlayMode[]).forEach((k) => {
        modeBtns![k].classList.toggle('on', mode === k);
        modeBtns![k].disabled = k !== 'off' && refImg === null;
      });
    }
    if (fileLabelEl) {
      fileLabelEl.textContent = refImg ? refName : 'Drop PNG/JPG or choose file';
    }
    if (clearBtn) clearBtn.hidden = refImg === null;
    if (opacityInput) {
      opacityInput.value = String(Math.round(opacity * 100));
      opacityInput.disabled = refImg === null || mode === 'off';
    }
    if (opacityOut) opacityOut.textContent = `${Math.round(opacity * 100)}%`;
    if (placeBtn) {
      placeBtn.classList.toggle('on', placing);
      placeBtn.disabled = refImg === null || mode === 'off' || (anchors.length >= MAX_ANCHORS && !placing);
      placeBtn.textContent = placing ? '✓ Done Anchors' : 'Place Anchors';
    }
    if (resetBtn) resetBtn.disabled = anchors.length === 0 && pendingRef === null;
    if (pairCountEl) pairCountEl.textContent = `Pairs: ${anchors.length} / ${MAX_ANCHORS}`;
    if (statusEl) {
      if (!refImg) {
        statusEl.textContent = 'Local-only (never uploaded).';
      } else if (mode === 'off') {
        statusEl.textContent = 'Loaded. Select Blend or Side-by-Side.';
      } else if (placing) {
        if (anchors.length >= MAX_ANCHORS) {
          statusEl.textContent = '4/4 pairs set (least-squares affine active).';
        } else if (!pendingRef) {
          statusEl.textContent = `Click landmark #${anchors.length + 1} on REF image.`;
        } else {
          statusEl.textContent = `Now click matching #${anchors.length + 1} on sim B-mode.`;
        }
      } else if (anchors.length >= 3) {
        statusEl.textContent = `2D affine alignment (${anchors.length} pairs).`;
      } else if (anchors.length > 0) {
        statusEl.textContent = `${anchors.length === 1 ? 'Translation' : 'Similarity'} alignment (${anchors.length} pair${anchors.length > 1 ? 's' : ''}).`;
      } else {
        statusEl.textContent = 'Fit centered (add 3–4 pairs for affine align).';
      }
    }
    render();
  }

  function handleRefCanvasClick(canvas: HTMLCanvasElement, e: MouseEvent) {
    if (!refImg || !placing || pendingRef !== null || anchors.length >= MAX_ANCHORS) return;
    const rect = canvas.getBoundingClientRect();
    const cx = e.clientX - rect.left;
    const cy = e.clientY - rect.top;
    const r = getImageRectInCanvas(refImg.naturalWidth, refImg.naturalHeight, rect.width, rect.height);
    if (cx < r.x || cx > r.x + r.w || cy < r.y || cy > r.y + r.h) return;
    pendingRef = {
      x: (cx - r.x) / Math.max(1e-6, r.s),
      y: (cy - r.y) / Math.max(1e-6, r.s),
    };
    e.stopPropagation();
    syncUI();
  }

  function loadFile(file: File | undefined | null) {
    if (!file) return;
    if (!file.type.startsWith('image/') && !/\.(png|jpe?g)$/i.test(file.name)) {
      if (statusEl) statusEl.textContent = 'Select a PNG or JPG image.';
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (disposed || typeof reader.result !== 'string') return;
      const img = new Image();
      img.onload = () => {
        if (disposed) return;
        refImg = img;
        refName = file.name.slice(0, 32);
        anchors = [];
        pendingRef = null;
        placing = false;
        if (mode === 'off') mode = 'blend';
        syncUI();
      };
      img.onerror = () => {
        if (statusEl) statusEl.textContent = 'Could not decode image file.';
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  }

  function clearFile() {
    refImg = null;
    refName = '';
    anchors = [];
    pendingRef = null;
    placing = false;
    mode = 'off';
    if (fileInput) fileInput.value = '';
    syncUI();
  }

  const onSbsClick = (e: MouseEvent) => handleRefCanvasClick(sbsCanvas, e);
  sbsCanvas.addEventListener('click', onSbsClick);

  // Build collapsible UI inside #physicsGrp
  if (drawerParent) {
    detailsEl = document.createElement('details');
    detailsEl.className = 'ref-ovl-details';
    detailsEl.id = 'refOverlayGrp';

    const summary = document.createElement('summary');
    summary.textContent = 'Reference Overlay (local file)';
    detailsEl.appendChild(summary);

    dropZone = document.createElement('label');
    dropZone.className = 'ref-ovl-drop';
    fileLabelEl = document.createElement('span');
    fileLabelEl.className = 'ref-ovl-fname';
    fileLabelEl.textContent = 'Drop PNG/JPG or choose file';
    fileInput = document.createElement('input');
    fileInput.type = 'file';
    fileInput.accept = 'image/png,image/jpeg';
    fileInput.hidden = true;
    clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'chip ref-ovl-clear';
    clearBtn.textContent = '✕';
    clearBtn.title = 'Clear reference image';
    clearBtn.hidden = true;
    dropZone.append(fileLabelEl, fileInput, clearBtn);

    fileInput.onchange = () => loadFile(fileInput?.files?.[0]);
    clearBtn.onclick = (ev) => { ev.preventDefault(); ev.stopPropagation(); clearFile(); };
    dropZone.ondragover = (ev) => { ev.preventDefault(); dropZone?.classList.add('drag'); };
    dropZone.ondragleave = () => { dropZone?.classList.remove('drag'); };
    dropZone.ondrop = (ev) => {
      ev.preventDefault();
      dropZone?.classList.remove('drag');
      loadFile(ev.dataTransfer?.files?.[0]);
    };

    const modeRow = document.createElement('div');
    modeRow.className = 'v4-row';
    const modeLbl = document.createElement('span');
    modeLbl.textContent = 'Mode';
    const segWrap = document.createElement('div');
    segWrap.className = 'seg ref-ovl-seg';
    const mkBtn = (m: RefOverlayMode, txt: string) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = txt;
      b.onclick = () => {
        if (m !== 'off' && !refImg) return;
        mode = m;
        if (m === 'off') { placing = false; pendingRef = null; }
        syncUI();
      };
      segWrap.appendChild(b);
      return b;
    };
    modeBtns = {
      off: mkBtn('off', 'Off'),
      blend: mkBtn('blend', 'Blend'),
      'side-by-side': mkBtn('side-by-side', 'Side-by-Side'),
    };
    modeRow.append(modeLbl, segWrap);

    const opRow = document.createElement('div');
    opRow.className = 'sl';
    const opLbl = document.createElement('span');
    opLbl.textContent = 'Opacity';
    opacityInput = document.createElement('input');
    opacityInput.type = 'range';
    opacityInput.min = '0';
    opacityInput.max = '100';
    opacityInput.step = '1';
    opacityInput.value = '50';
    opacityOut = document.createElement('output');
    opacityOut.textContent = '50%';
    opacityInput.oninput = () => {
      opacity = Math.max(0, Math.min(1, Number(opacityInput!.value) / 100));
      opacityOut!.textContent = `${Math.round(opacity * 100)}%`;
      render();
    };
    opRow.append(opLbl, opacityInput, opacityOut);

    const anchorRow = document.createElement('div');
    anchorRow.className = 'v4-row ref-ovl-actions';
    placeBtn = document.createElement('button');
    placeBtn.type = 'button';
    placeBtn.className = 'chip';
    placeBtn.textContent = 'Place Anchors';
    placeBtn.onclick = () => {
      if (!refImg || mode === 'off') return;
      placing = !placing;
      if (!placing) pendingRef = null;
      syncUI();
    };
    pairCountEl = document.createElement('span');
    pairCountEl.className = 'ref-ovl-count';
    pairCountEl.textContent = 'Pairs: 0 / 4';
    resetBtn = document.createElement('button');
    resetBtn.type = 'button';
    resetBtn.className = 'chip';
    resetBtn.textContent = 'Reset';
    resetBtn.onclick = () => {
      anchors = [];
      pendingRef = null;
      syncUI();
    };
    anchorRow.append(placeBtn, pairCountEl, resetBtn);

    thumbWrap = document.createElement('div');
    thumbWrap.className = 'ref-ovl-thumb-wrap';
    thumbWrap.hidden = true;
    thumbCanvas = document.createElement('canvas');
    thumbCanvas.className = 'ref-ovl-thumb';
    thumbCanvas.addEventListener('click', (e) => handleRefCanvasClick(thumbCanvas!, e));
    thumbWrap.appendChild(thumbCanvas);

    statusEl = document.createElement('div');
    statusEl.className = 'v4-note';
    statusEl.textContent = 'Local-only (never uploaded).';

    detailsEl.append(dropZone, modeRow, opRow, anchorRow, thumbWrap, statusEl);
    drawerParent.appendChild(detailsEl);
  }

  syncUI();

  return {
    getMode: () => mode,
    setMode: (next: RefOverlayMode) => {
      if (next !== 'off' && !refImg) return;
      mode = next;
      if (next === 'off') { placing = false; pendingRef = null; }
      syncUI();
    },
    getAnchors: () => anchors.map((a) => ({ ref: { ...a.ref }, sim: { ...a.sim } })),
    resetAnchors: () => {
      anchors = [];
      pendingRef = null;
      syncUI();
    },
    isPlacingAnchors: () => placing && mode !== 'off' && refImg !== null,
    handleSimPointerDown: (e: PointerEvent) => {
      if (!placing || mode === 'off' || !refImg || !pendingRef) return false;
      if ((e.target as HTMLElement).closest('.panel-tools, .sweep-bar, .ref-ovl-sbs')) return false;
      const rect = usPanel.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return false;
      const sx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const sy = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
      anchors.push({ ref: pendingRef, sim: { x: sx, y: sy } });
      pendingRef = null;
      if (anchors.length >= MAX_ANCHORS) placing = false;
      syncUI();
      return true;
    },
    resize: () => { render(); },
    dispose: () => {
      disposed = true;
      sbsCanvas.removeEventListener('click', onSbsClick);
      blendCanvas.remove();
      pinCanvas.remove();
      sbsPane.remove();
      detailsEl?.remove();
    },
  };
}
