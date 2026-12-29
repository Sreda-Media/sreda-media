import { initThemeToggle } from "./theme-transition";

export interface SiteChromeOptions {
  enableCursorTrail?: boolean;
}

export function initSiteChrome(options: SiteChromeOptions = {}): void {
  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;

  // 1. Theme toggle & pixel wave
  initThemeToggle();

  // 2. Shared mobile navigation drawer (closes cleanly on breakpoint change & Escape)
  const menuBtn = document.querySelector<HTMLButtonElement>(".mobile-menu-btn");
  const drawer = document.getElementById("mobile-drawer");
  if (menuBtn && drawer) {
    const mobileNavMq = window.matchMedia("(max-width: 860px)");
    let closeTimer = 0;

    const setMenuOpen = (open: boolean, immediate = false) => {
      window.clearTimeout(closeTimer);
      const next = open && mobileNavMq.matches;
      menuBtn.setAttribute("aria-expanded", String(next));
      menuBtn.setAttribute(
        "aria-label",
        next ? "Закрыть меню" : "Открыть меню",
      );
      menuBtn.classList.toggle("is-open", next);

      if (next) {
        drawer.hidden = false;
        requestAnimationFrame(() => drawer.classList.add("is-open"));
      } else {
        drawer.classList.remove("is-open");
        if (immediate || reducedMotion) {
          drawer.hidden = true;
        } else {
          closeTimer = window.setTimeout(() => {
            if (!drawer.classList.contains("is-open")) {
              drawer.hidden = true;
            }
          }, 220);
        }
      }
    };

    menuBtn.addEventListener("click", () => {
      const expanded = menuBtn.getAttribute("aria-expanded") === "true";
      setMenuOpen(!expanded);
    });

    drawer.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setMenuOpen(false));
    });

    const handleBreakpointChange = () => {
      if (!mobileNavMq.matches) {
        setMenuOpen(false, true);
      }
    };

    if (typeof mobileNavMq.addEventListener === "function") {
      mobileNavMq.addEventListener("change", handleBreakpointChange);
    }
    window.addEventListener("resize", handleBreakpointChange, {
      passive: true,
    });

    document.addEventListener("keydown", (event) => {
      if (
        event.key === "Escape" &&
        menuBtn.getAttribute("aria-expanded") === "true"
      ) {
        setMenuOpen(false);
        menuBtn.focus();
      }
    });
  }

  // 3. Shared desktop pixel cursor (never hides native cursor when blurred or inactive)
  const siteCursor = document.getElementById("site-cursor");
  if (siteCursor) {
    const mobileCursorMq = window.matchMedia(
      "(max-width: 860px), (hover: none) and (pointer: coarse), (any-hover: none)",
    );
    let targetX = -120;
    let targetY = -120;
    let cursorX = -120;
    let cursorY = -120;
    let cursorVisible = false;
    let rafId = 0;
    let lastTouchTime = 0;

    const hideCursor = () => {
      cursorVisible = false;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
      siteCursor.classList.remove("is-active", "is-hover");
      document.documentElement.classList.remove("has-custom-cursor");
    };

    const syncCursorMount = () => {
      const fsEl = document.fullscreenElement;
      if (fsEl) {
        if (fsEl instanceof HTMLElement && fsEl.tagName !== "VIDEO") {
          if (siteCursor.parentElement !== fsEl) {
            fsEl.appendChild(siteCursor);
          }
          return true;
        }
        hideCursor();
        return false;
      }
      if (siteCursor.parentElement !== document.body) {
        document.body.appendChild(siteCursor);
      }
      return true;
    };

    const renderCursor = () => {
      if (mobileCursorMq.matches || !cursorVisible || document.hidden) {
        hideCursor();
        return;
      }
      const ease = reducedMotion ? 1 : 0.72;
      cursorX += (targetX - cursorX) * ease;
      cursorY += (targetY - cursorY) * ease;
      if (
        Math.abs(targetX - cursorX) < 0.1 &&
        Math.abs(targetY - cursorY) < 0.1
      ) {
        cursorX = targetX;
        cursorY = targetY;
        siteCursor.style.transform = `translate3d(${cursorX.toFixed(2)}px, ${cursorY.toFixed(2)}px, 0)`;
        rafId = 0;
        return;
      }
      siteCursor.style.transform = `translate3d(${cursorX.toFixed(2)}px, ${cursorY.toFixed(2)}px, 0)`;
      rafId = requestAnimationFrame(renderCursor);
    };

    const isInsideViewport = (x: number, y: number) =>
      Number.isFinite(x) &&
      Number.isFinite(y) &&
      x >= 0 &&
      y >= 0 &&
      x <= window.innerWidth &&
      y <= window.innerHeight;

    const showAt = (x: number, y: number) => {
      if (
        mobileCursorMq.matches ||
        document.hidden ||
        !isInsideViewport(x, y)
      ) {
        hideCursor();
        return;
      }
      if (!syncCursorMount()) return;
      targetX = x;
      targetY = y;
      if (!cursorVisible) {
        cursorX = x;
        cursorY = y;
        cursorVisible = true;
        siteCursor.style.transform = `translate3d(${cursorX.toFixed(2)}px, ${cursorY.toFixed(2)}px, 0)`;
        siteCursor.classList.add("is-active");
        document.documentElement.classList.add("has-custom-cursor");
      }
      if (!rafId) {
        rafId = requestAnimationFrame(renderCursor);
      }
    };

    document.addEventListener(
      "pointermove",
      (event) => {
        if (event.pointerType === "touch") {
          lastTouchTime = Date.now();
          hideCursor();
          return;
        }
        if (mobileCursorMq.matches) {
          hideCursor();
          return;
        }
        showAt(event.clientX, event.clientY);
      },
      { passive: true, capture: true },
    );

    document.addEventListener(
      "mousemove",
      (event) => {
        if (mobileCursorMq.matches || Date.now() - lastTouchTime < 700) {
          return;
        }
        showAt(event.clientX, event.clientY);
      },
      { passive: true, capture: true },
    );

    document.addEventListener(
      "pointerdown",
      (event) => {
        if (event.pointerType === "touch") {
          lastTouchTime = Date.now();
          hideCursor();
          return;
        }
        if (!mobileCursorMq.matches) {
          showAt(event.clientX, event.clientY);
        }
      },
      { passive: true, capture: true },
    );

    window.addEventListener(
      "touchstart",
      () => {
        lastTouchTime = Date.now();
        hideCursor();
      },
      { passive: true },
    );

    document.addEventListener("fullscreenchange", () => {
      if (!syncCursorMount()) return;
      if (cursorVisible && !mobileCursorMq.matches && !document.hidden) {
        document.documentElement.classList.add("has-custom-cursor");
        siteCursor.classList.add("is-active");
      }
    });

    window.addEventListener(
      "resize",
      () => {
        if (mobileCursorMq.matches) hideCursor();
      },
      { passive: true },
    );

    document.addEventListener(
      "mouseover",
      (event) => {
        if (!cursorVisible || mobileCursorMq.matches) return;
        const target = event.target as Element | null;
        siteCursor.classList.toggle(
          "is-hover",
          Boolean(
            target?.closest(
              "a, button, [role='button'], [role='slider'], .rubric-card, .contact-link, .feed-row, .filter-chip, .code-card, .px-video, .px-progress, .px-volume, .theme-toggle",
            ),
          ),
        );
      },
      { passive: true, capture: true },
    );

    document.addEventListener("mouseleave", hideCursor);
    document.addEventListener("pointercancel", hideCursor);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) hideCursor();
    });
    window.addEventListener("blur", hideCursor);
    window.addEventListener("pagehide", hideCursor);
  }

  // 4. Progressive scroll reveals (content stays 100% visible without JS)
  const heroReveals = document.querySelectorAll(".reveal-hero");
  const reveals = document.querySelectorAll(".reveal");
  if (reducedMotion || typeof IntersectionObserver === "undefined") {
    heroReveals.forEach((el) => el.classList.add("is-visible"));
    reveals.forEach((el) => el.classList.add("is-visible"));
  } else {
    requestAnimationFrame(() => {
      heroReveals.forEach((el) => el.classList.add("is-visible"));
    });

    const revealObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            revealObserver.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -24px 0px" },
    );
    reveals.forEach((el) => revealObserver.observe(el));
  }

  // 5. Ambient floating pixel canvas
  const canvas = document.getElementById(
    "pixel-field",
  ) as HTMLCanvasElement | null;
  if (!canvas || reducedMotion) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const enableTrail = Boolean(options.enableCursorTrail);

  const paletteLight = [
    "rgba(55, 77, 119, 0.22)",
    "rgba(82, 118, 180, 0.24)",
    "rgba(130, 165, 232, 0.30)",
    "rgba(36, 84, 198, 0.18)",
    "rgba(255, 255, 255, 0.68)",
  ];

  const paletteDark = [
    "rgba(110, 160, 245, 0.32)",
    "rgba(134, 242, 209, 0.28)",
    "rgba(175, 199, 255, 0.24)",
    "rgba(70, 122, 235, 0.28)",
    "rgba(235, 244, 255, 0.34)",
  ];

  interface Particle {
    baseX: number;
    baseY: number;
    x: number;
    y: number;
    vx: number;
    vy: number;
    size: number;
    colorIdx: number;
    phase: number;
    speed: number;
    driftX: number;
    driftY: number;
    alphaBase: number;
  }

  interface TrailPixel {
    x: number;
    y: number;
    size: number;
    life: number;
    maxLife: number;
    color: string;
  }

  let width = 0;
  let height = 0;
  let dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  let particles: Particle[] = [];
  let fieldFrameId = 0;
  const trails: TrailPixel[] = [];
  const pointer = {
    x: -9999,
    y: -9999,
    lastX: -9999,
    lastY: -9999,
    active: false,
  };
  const gridStep = 10;
  const isMobileViewport = () => window.innerWidth <= 860;

  const renderFrame = (time: number) => {
    ctx.clearRect(0, 0, width, height);
    const pal =
      document.documentElement.dataset.theme === "dark"
        ? paletteDark
        : paletteLight;
    const animateParticles = !isMobileViewport();
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      let boost = 0;
      if (animateParticles) {
        const tx = p.baseX + Math.sin(time * p.speed + p.phase) * p.driftX;
        const ty =
          p.baseY + Math.cos(time * p.speed * 0.85 + p.phase) * p.driftY;
        p.vx += (tx - p.x) * 0.018;
        p.vy += (ty - p.y) * 0.018;

        if (pointer.active) {
          const dx = p.x - pointer.x;
          const dy = p.y - pointer.y;
          const dist = Math.hypot(dx, dy);
          if (dist < 145 && dist > 1) {
            const f = (1 - dist / 145) * 1.1;
            p.vx += (dx / dist) * f;
            p.vy += (dy / dist) * f;
            boost = 1 - dist / 145;
          }
        }
        p.vx *= 0.88;
        p.vy *= 0.88;
        p.x += p.vx;
        p.y += p.vy;
      }

      const breathe = animateParticles
        ? 0.65 + 0.35 * Math.sin(time * 0.0014 + p.phase)
        : 0.85;
      ctx.globalAlpha = Math.min(1, p.alphaBase * breathe + boost * 0.4);
      ctx.fillStyle = pal[p.colorIdx];
      const s = Math.round(p.size + boost * 2.5);
      ctx.fillRect(Math.round(p.x - s / 2), Math.round(p.y - s / 2), s, s);
    }

    for (let i = trails.length - 1; i >= 0; i--) {
      const t = trails[i];
      t.life += 1;
      if (t.life >= t.maxLife) {
        trails.splice(i, 1);
        continue;
      }
      const progress = t.life / t.maxLife;
      const envelope = Math.sin(progress * Math.PI);
      ctx.globalAlpha = envelope * 0.65;
      ctx.fillStyle = t.color;
      ctx.fillRect(t.x, t.y - progress * 8, t.size, t.size);
    }

    ctx.globalAlpha = 1;
  };

  const draw = (time: number) => {
    if (isMobileViewport() || document.hidden) {
      fieldFrameId = 0;
      return;
    }
    renderFrame(time);
    fieldFrameId = requestAnimationFrame(draw);
  };

  const syncFieldLoop = () => {
    if (isMobileViewport() || document.hidden) {
      if (fieldFrameId) {
        cancelAnimationFrame(fieldFrameId);
        fieldFrameId = 0;
      }
      if (isMobileViewport() && !document.hidden) {
        renderFrame(0);
      }
      return;
    }
    if (!fieldFrameId) {
      fieldFrameId = requestAnimationFrame(draw);
    }
  };

  const resize = () => {
    width = window.innerWidth;
    height = window.innerHeight;
    dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const maxCount = isMobileViewport() ? 18 : 48;
    const count = Math.max(
      14,
      Math.min(maxCount, Math.floor((width * height) / 30000)),
    );
    particles = Array.from({ length: count }, (_, i) => {
      const bx = Math.round((Math.random() * width) / gridStep) * gridStep;
      const by = Math.round((Math.random() * height) / gridStep) * gridStep;
      return {
        baseX: bx,
        baseY: by,
        x: bx,
        y: by,
        vx: 0,
        vy: 0,
        size: [6, 8, 10, 12][i % 4],
        colorIdx: i % paletteLight.length,
        phase: Math.random() * Math.PI * 2,
        speed: 0.00045 + Math.random() * 0.0005,
        driftX: (Math.random() - 0.5) * 26,
        driftY: (Math.random() - 0.5) * 26,
        alphaBase: 0.34 + Math.random() * 0.46,
      };
    });
    syncFieldLoop();
  };

  resize();
  window.addEventListener("resize", resize, { passive: true });
  document.addEventListener("visibilitychange", syncFieldLoop);
  window.addEventListener(
    "pointermove",
    (e) => {
      if (e.pointerType !== "mouse" || window.innerWidth <= 860) {
        pointer.active = false;
        return;
      }
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      pointer.active = true;

      if (enableTrail) {
        const dist = Math.hypot(
          pointer.x - pointer.lastX,
          pointer.y - pointer.lastY,
        );
        if (dist > 28) {
          pointer.lastX = pointer.x;
          pointer.lastY = pointer.y;
          const snappedX = Math.round(pointer.x / gridStep) * gridStep;
          const snappedY = Math.round(pointer.y / gridStep) * gridStep;
          const isDark = document.documentElement.dataset.theme === "dark";
          trails.push({
            x: snappedX + (Math.random() > 0.5 ? gridStep : -gridStep),
            y: snappedY + (Math.random() > 0.5 ? gridStep : -gridStep),
            size: Math.random() > 0.45 ? 8 : 6,
            life: 0,
            maxLife: 48 + Math.random() * 26,
            color: isDark
              ? Math.random() > 0.4
                ? "rgba(110, 160, 245, 0.42)"
                : "rgba(134, 242, 209, 0.48)"
              : Math.random() > 0.35
                ? "rgba(55, 92, 178, 0.34)"
                : "rgba(134, 175, 245, 0.45)",
          });
          if (trails.length > 26) trails.shift();
        }
      }
    },
    { passive: true },
  );
  window.addEventListener("mouseleave", () => {
    pointer.active = false;
  });

  window.addEventListener("sreda-theme-wave", (event) => {
    const detail = (event as CustomEvent<{ x: number; y: number }>).detail;
    if (!detail) return;
    if (isMobileViewport()) {
      window.requestAnimationFrame(() => renderFrame(0));
      return;
    }
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      const dx = p.x - detail.x;
      const dy = p.y - detail.y;
      const dist = Math.hypot(dx, dy) || 1;
      const kick = Math.max(2.5, 9 - dist / 220);
      p.vx += (dx / dist) * kick;
      p.vy += (dy / dist) * kick;
    }
  });
}
