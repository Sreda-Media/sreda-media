export type SiteTheme = "dark" | "light";

interface PixelCell {
  x: number;
  y: number;
  dist: number;
  noise: number;
  scoutOffset: number;
  colorIdx: number;
  accentIdx: number;
  isScout: boolean;
  isSpark: boolean;
  trailBias: number;
}

interface ActiveRun {
  rafId: number;
  cancelled: boolean;
  clipAnim?: Animation;
  transition?: { skipTransition?: () => void };
}

let activeRun: ActiveRun | null = null;
let waveCanvas: HTMLCanvasElement | null = null;

function ensureWaveCanvas(): HTMLCanvasElement {
  if (waveCanvas && document.body.contains(waveCanvas)) {
    return waveCanvas;
  }
  const existing = document.getElementById(
    "theme-pixel-wave",
  ) as HTMLCanvasElement | null;
  if (existing) {
    waveCanvas = existing;
    return existing;
  }
  const canvas = document.createElement("canvas");
  canvas.id = "theme-pixel-wave";
  canvas.className = "theme-pixel-wave";
  canvas.setAttribute("aria-hidden", "true");
  document.body.appendChild(canvas);
  waveCanvas = canvas;
  return canvas;
}

function hash2D(cx: number, cy: number, seed: number): number {
  let n =
    Math.imul(cx, 374761393) +
    Math.imul(cy, 668265263) +
    Math.imul(seed, 1442695041);
  n = (n ^ (n >>> 13)) * 1274126177;
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
}

function easeWave(t: number): number {
  const clamped = Math.max(0, Math.min(1, t));
  return 1 - Math.pow(1 - clamped, 2.05);
}

function buildClipKeyframes(
  originX: number,
  originY: number,
  travelMax: number,
  seamOffset: number,
): string[] {
  const steps = 32;
  const frames: string[] = [];
  for (let i = 0; i <= steps; i++) {
    const p = i / steps;
    const waveR = easeWave(p) * travelMax;
    const clipR = Math.max(0, waveR - seamOffset);
    frames.push(
      `circle(${clipR.toFixed(1)}px at ${originX.toFixed(1)}px ${originY.toFixed(1)}px)`,
    );
  }
  return frames;
}

function cleanupWave(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  }
  canvas.classList.remove("is-active");
  document.documentElement.classList.remove("is-theme-transitioning");
}

export function initThemeToggle() {
  const themeBtns = document.querySelectorAll<HTMLButtonElement>(
    "[data-theme-toggle]",
  );
  const themeMeta = document.querySelector('meta[name="theme-color"]');

  const applyTheme = (theme: SiteTheme, persist = false) => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.classList.toggle("light", theme === "light");
    if (themeMeta) {
      themeMeta.setAttribute(
        "content",
        theme === "dark" ? "#0b1222" : "#e8f0fc",
      );
    }
    themeBtns.forEach((btn) => {
      const isDark = theme === "dark";
      btn.setAttribute("aria-pressed", String(isDark));
      btn.setAttribute(
        "aria-label",
        isDark ? "Включить светлую тему" : "Включить тёмную тему",
      );
      btn.setAttribute("title", isDark ? "Светлая тема" : "Тёмная тема");
    });
    if (persist) {
      try {
        localStorage.setItem("sreda-theme", theme);
      } catch {
        // Хранилище недоступно: тема действует только в этой вкладке.
      }
    }
  };

  const initialTheme: SiteTheme =
    document.documentElement.dataset.theme === "dark" ? "dark" : "light";
  applyTheme(initialTheme, false);

  const runPixelWave = (nextTheme: SiteTheme, sourceBtn?: HTMLElement) => {
    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;

    if (reducedMotion) {
      applyTheme(nextTheme, true);
      return;
    }

    // Cancel any previous wave cleanly
    if (activeRun) {
      activeRun.cancelled = true;
      cancelAnimationFrame(activeRun.rafId);
      try {
        activeRun.clipAnim?.cancel();
      } catch {
        // Анимация уже завершилась.
      }
      try {
        activeRun.transition?.skipTransition?.();
      } catch {
        // Переход уже завершён.
      }
      activeRun = null;
    }

    const width = window.innerWidth;
    const height = window.innerHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    let originX = width - 84;
    let originY = 38;
    if (sourceBtn) {
      const rect = sourceBtn.getBoundingClientRect();
      originX = rect.left + rect.width / 2;
      originY = rect.top + rect.height / 2;
      sourceBtn.classList.remove("is-bursting");
      void sourceBtn.offsetWidth;
      sourceBtn.classList.add("is-bursting");
      window.setTimeout(() => sourceBtn.classList.remove("is-bursting"), 460);
    }

    // Notify ambient pixel field to ripple outward from the button
    window.dispatchEvent(
      new CustomEvent("sreda-theme-wave", {
        detail: { x: originX, y: originY, theme: nextTheme },
      }),
    );

    const canvas = ensureWaveCanvas();
    canvas.width = Math.ceil(width * dpr);
    canvas.height = Math.ceil(height * dpr);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      applyTheme(nextTheme, true);
      return;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const cell = width <= 640 ? 20 : 28;
    const cols = Math.ceil(width / cell) + 1;
    const rows = Math.ceil(height / cell) + 1;
    const seed = Math.floor(Math.random() * 100000);

    const maxCornerDist = Math.max(
      Math.hypot(originX, originY),
      Math.hypot(width - originX, originY),
      Math.hypot(originX, height - originY),
      Math.hypot(width - originX, height - originY),
    );

    // Bounded noise within [-2.1*cell, +2.1*cell] so the solid pixel wall 100% covers the clip seam
    const cells: PixelCell[] = [];
    for (let row = 0; row < rows; row++) {
      const cy = row * cell + cell * 0.5;
      for (let col = 0; col < cols; col++) {
        const cx = col * cell + cell * 0.5;
        const dist = Math.hypot(cx - originX, cy - originY);

        // Chunky 2x2 clusters + per-cell jitter for ragged "biting" teeth
        const clusterNoise =
          (hash2D(col >> 1, row >> 1, seed + 17) - 0.5) * cell * 2.6;
        const fineNoise = (hash2D(col, row, seed + 53) - 0.5) * cell * 1.6;
        const noise = clusterNoise + fineNoise;

        const roll = hash2D(col, row, seed + 97);
        const isScout = roll > 0.82;
        const isSpark = roll < 0.22;
        const scoutOffset = isScout ? cell * (1.2 + (roll - 0.82) * 14) : 0;

        cells.push({
          x: col * cell,
          y: row * cell,
          dist,
          noise,
          scoutOffset,
          colorIdx: Math.floor(hash2D(col, row, seed + 131) * 4),
          accentIdx: Math.floor(hash2D(col, row, seed + 199) * 3),
          isScout,
          isSpark,
          trailBias: hash2D(col, row, seed + 251) * cell * 1.6,
        });
      }
    }

    // Incoming theme palette that visually "devours" the page
    const bodyColors =
      nextTheme === "dark"
        ? ["#0b1222", "#0f1930", "#152447", "#0d162b"]
        : ["#eef4fc", "#f6faff", "#e1ebfa", "#ebf2fe"];

    const edgeAccents =
      nextTheme === "dark"
        ? ["#2b5cd4", "#6ea0f5", "#86f2d1"]
        : ["#2454c6", "#6ea0f5", "#ffffff"];

    const edgeRim =
      nextTheme === "dark"
        ? "rgba(134, 242, 209, 0.42)"
        : "rgba(36, 84, 198, 0.28)";

    const startViewTransition = (
      document as Document & {
        startViewTransition?: (cb: () => void) => {
          ready: Promise<void>;
          finished: Promise<void>;
          skipTransition: () => void;
        };
      }
    ).startViewTransition?.bind(document);

    const leadBand = cell * 3.8;
    const seamOffset = cell * 2.4;
    const solidBand = cell * 5.0; // Strictly spans [-2.1..+2.1] noise around seamOffset
    const trailBand = cell * 4.4;
    const duration = width <= 640 ? 740 : 840;
    // Extra margin guarantees all trailing pixels dissolve completely before teardown
    const travelMax = maxCornerDist + solidBand + trailBand + cell * 8;

    const runState: ActiveRun = {
      rafId: 0,
      cancelled: false,
    };
    activeRun = runState;

    const drawPixelWaveFrame = (
      waveR: number,
      mode: "view-transition" | "fallback",
      fallbackProgress: number,
    ) => {
      ctx.clearRect(0, 0, width, height);

      if (mode === "view-transition") {
        for (let i = 0; i < cells.length; i++) {
          const c = cells[i];
          const delta = c.dist + c.noise - waveR;

          // Far behind: clean new theme already revealed
          if (delta < -(solidBand + trailBand + c.trailBias)) continue;

          // Ahead of main wave: occasional scout pixels leap forward and "bite" the old theme
          if (delta > leadBand) {
            if (c.isScout && delta <= leadBand + c.scoutOffset) {
              const st = 1 - (delta - leadBand) / Math.max(1, c.scoutOffset);
              const size = Math.max(4, Math.round(cell * (0.28 + st * 0.34)));
              const offset = Math.round((cell - size) * 0.5);
              ctx.fillStyle =
                st > 0.55 ? bodyColors[c.colorIdx] : edgeAccents[c.accentIdx];
              ctx.fillRect(c.x + offset, c.y + offset, size, size);
            }
            continue;
          }

          if (delta > 0) {
            // Leading "devouring" teeth: chunky pixels expand and consume old theme
            const t = 1 - delta / leadBand; // 0 -> 1
            if (t < 0.14 && !c.isScout) continue;

            const step = t > 0.7 ? 1 : t > 0.44 ? 0.8 : t > 0.24 ? 0.56 : 0.36;
            const size = Math.max(4, Math.round((cell + 1) * step));
            const offset = Math.round((cell - size) * 0.5);

            const useAccent =
              (c.isScout && t < 0.58) || (c.isSpark && t < 0.62) || t < 0.26;
            ctx.fillStyle = useAccent
              ? edgeAccents[c.accentIdx]
              : bodyColors[c.colorIdx];
            ctx.fillRect(c.x + offset, c.y + offset, size, size);

            if (useAccent && size >= 10) {
              ctx.fillStyle = edgeRim;
              ctx.fillRect(c.x + offset, c.y + offset, size, 2);
            }
          } else if (delta >= -solidBand) {
            // Dense wall of incoming-theme pixels completely concealing the clip seam
            const innerT = -delta / solidBand;
            const isGlitchAccent = c.isSpark && innerT > 0.12 && innerT < 0.38;
            ctx.fillStyle = isGlitchAccent
              ? edgeAccents[c.accentIdx]
              : bodyColors[c.colorIdx];
            ctx.fillRect(c.x, c.y, cell + 1, cell + 1);
          } else {
            // Trailing pixel scatter dissolving away to uncover the crisp new theme
            const backDist = -delta - solidBand;
            const span = trailBand + c.trailBias;
            const fade = 1 - backDist / span;
            if (fade <= 0.08) continue;

            const step =
              fade > 0.7 ? 0.86 : fade > 0.45 ? 0.6 : fade > 0.24 ? 0.38 : 0.2;
            const size = Math.max(3, Math.round(cell * step));
            const offset = Math.round((cell - size) * 0.5);

            ctx.fillStyle =
              c.isSpark && fade < 0.48
                ? edgeAccents[c.accentIdx]
                : bodyColors[c.colorIdx];
            ctx.fillRect(c.x + offset, c.y + offset, size, size);
          }
        }
      } else {
        // Fallback without View Transitions API: flood with pixels, flip theme, dissolve outward
        const fillPhase = Math.min(1, fallbackProgress / 0.52);
        const clearPhase = Math.max(0, (fallbackProgress - 0.5) / 0.5);
        const coverR =
          easeWave(fillPhase) * (maxCornerDist + leadBand + cell * 4);
        const revealR =
          easeWave(clearPhase) * (maxCornerDist + trailBand + cell * 5);

        for (let i = 0; i < cells.length; i++) {
          const c = cells[i];
          const d = c.dist + c.noise;
          if (d > coverR + leadBand) continue;
          if (clearPhase > 0 && d < revealR - trailBand) continue;

          if (clearPhase > 0 && d < revealR) {
            const fade = Math.max(0, 1 - (revealR - d) / trailBand);
            if (fade <= 0.1) continue;
            const size = Math.max(4, Math.round(cell * fade));
            const offset = Math.round((cell - size) * 0.5);
            ctx.fillStyle =
              c.isSpark && fade < 0.5
                ? edgeAccents[c.accentIdx]
                : bodyColors[c.colorIdx];
            ctx.fillRect(c.x + offset, c.y + offset, size, size);
          } else if (d > coverR) {
            const t = 1 - (d - coverR) / leadBand;
            if (t <= 0.12) continue;
            const size = Math.max(4, Math.round((cell + 1) * t));
            const offset = Math.round((cell - size) * 0.5);
            ctx.fillStyle =
              t < 0.45 || c.isScout
                ? edgeAccents[c.accentIdx]
                : bodyColors[c.colorIdx];
            ctx.fillRect(c.x + offset, c.y + offset, size, size);
          } else {
            ctx.fillStyle = bodyColors[c.colorIdx];
            ctx.fillRect(c.x, c.y, cell + 1, cell + 1);
          }
        }
      }
    };

    document.documentElement.classList.add("is-theme-transitioning");
    canvas.classList.add("is-active");

    if (startViewTransition) {
      let vt: ReturnType<NonNullable<typeof startViewTransition>>;
      try {
        vt = startViewTransition(() => {
          applyTheme(nextTheme, true);
        });
      } catch {
        applyTheme(nextTheme, true);
        cleanupWave(canvas);
        activeRun = null;
        return;
      }

      runState.transition = vt;

      const clipFrames = buildClipKeyframes(
        originX,
        originY,
        travelMax,
        seamOffset,
      );

      vt.ready
        .then(() => {
          if (runState.cancelled) return;

          // Use fill: "none" so no stale WAAPI animation lingers onto future transitions;
          // the final keyframe already covers the entire viewport identically to clip-path: none.
          const clipAnim = document.documentElement.animate(
            { clipPath: clipFrames },
            {
              duration,
              easing: "linear",
              fill: "none",
              pseudoElement: "::view-transition-new(root)",
            },
          );
          runState.clipAnim = clipAnim;

          // Drive the pixel canvas strictly from clipAnim.currentTime so the pixel wall
          // and the underlying clip-path stay locked to the exact same compositor timeline.
          const tick = () => {
            if (runState.cancelled) {
              return;
            }
            if (
              clipAnim.playState === "finished" ||
              clipAnim.playState === "idle"
            ) {
              ctx.clearRect(0, 0, width, height);
              return;
            }
            const rawTime =
              typeof clipAnim.currentTime === "number"
                ? clipAnim.currentTime
                : 0;
            const p = Math.max(0, Math.min(1, rawTime / duration));
            const waveR = easeWave(p) * travelMax;
            drawPixelWaveFrame(waveR, "view-transition", p);

            if (p < 1) {
              runState.rafId = requestAnimationFrame(tick);
            } else {
              ctx.clearRect(0, 0, width, height);
            }
          };

          // Draw frame 0 immediately so the button burst starts on the very first painted frame
          drawPixelWaveFrame(0, "view-transition", 0);
          runState.rafId = requestAnimationFrame(tick);
        })
        .catch(() => {
          if (!runState.cancelled) {
            cleanupWave(canvas);
            if (activeRun === runState) activeRun = null;
          }
        });

      vt.finished
        .finally(() => {
          cancelAnimationFrame(runState.rafId);
          try {
            runState.clipAnim?.cancel();
          } catch {
            // Анимация уже завершилась.
          }
          if (!runState.cancelled) {
            cleanupWave(canvas);
            if (activeRun === runState) activeRun = null;
          }
        })
        .catch(() => {});
    } else {
      const fallbackDuration = 920;
      const startTime = performance.now();
      let switched = false;

      const tick = (now: number) => {
        if (runState.cancelled) return;
        const p = Math.min(1, (now - startTime) / fallbackDuration);
        if (!switched && p >= 0.5) {
          switched = true;
          applyTheme(nextTheme, true);
        }
        drawPixelWaveFrame(0, "fallback", p);

        if (p < 1) {
          runState.rafId = requestAnimationFrame(tick);
        } else {
          if (!switched) applyTheme(nextTheme, true);
          cleanupWave(canvas);
          if (activeRun === runState) activeRun = null;
        }
      };

      runState.rafId = requestAnimationFrame(tick);
    }
  };

  themeBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const next: SiteTheme =
        document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      runPixelWave(next, btn);
    });
  });

  window.addEventListener("storage", (e) => {
    if (
      e.key === "sreda-theme" &&
      (e.newValue === "dark" || e.newValue === "light")
    ) {
      applyTheme(e.newValue, false);
    }
  });
}
