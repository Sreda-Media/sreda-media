export function initHomePage(): void {
  const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;

  // 1. Scroll-driven morph: pixel "Среда" flies into header logo (keeps <h1> accessible)
  const siteHeader = document.getElementById("site-header");
  const headerInner = document.getElementById("header-inner");
  const headerBrand = document.getElementById("header-brand");
  const desktopNav = document.getElementById("desktop-nav");
  const heroTitle = document.getElementById("hero-title");
  const titleFlyer = document.getElementById("hero-title-flyer");

  if (
    siteHeader &&
    headerInner &&
    headerBrand &&
    desktopNav &&
    heroTitle &&
    titleFlyer
  ) {
    const clamp = (v: number, min: number, max: number) =>
      Math.max(min, Math.min(max, v));
    const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
    const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
    const easeInOutCubic = (t: number) =>
      t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

    let startLeft = 72;
    let startCenterY = 260;
    let startH = 140;
    let endLeft = 72;
    let endCenterY = 38;
    let endH = 30;
    let navCenterOffset = 0;
    let scrollRange = 230;
    let ticking = false;

    const isMorphDisabled = () => reducedMotion || window.innerWidth <= 860;

    const measure = () => {
      if (isMorphDisabled()) {
        navCenterOffset = 0;
        scrollRange = 260;
        return;
      }

      const scrollY = window.scrollY;
      const heroRect = heroTitle.getBoundingClientRect();
      const brandRect = headerBrand.getBoundingClientRect();
      const innerRect = headerInner.getBoundingClientRect();
      const navRect = desktopNav.getBoundingClientRect();

      startLeft = heroRect.left;
      startH = heroRect.height || 140;
      startCenterY = heroRect.top + scrollY + startH / 2;

      endLeft = brandRect.left;
      endH = brandRect.height || 28;
      endCenterY = brandRect.top + endH / 2;

      if (navRect.width > 0 && window.innerWidth > 860) {
        const headerCenterX = innerRect.left + innerRect.width / 2;
        const navCenterX = navRect.left + navRect.width / 2;
        const rawOffset = headerCenterX - navCenterX;
        const minOffset = brandRect.right + 28 - navRect.left;
        navCenterOffset = clamp(rawOffset, Math.min(minOffset, 0), 0);
      } else {
        navCenterOffset = 0;
      }

      scrollRange = clamp(startCenterY - endCenterY, 260, 360);
    };

    const updateScrollMorph = () => {
      ticking = false;
      const p = clamp(window.scrollY / scrollRange, 0, 1);
      siteHeader.style.setProperty("--scroll-p", p.toFixed(4));

      if (reducedMotion || window.innerWidth <= 860) {
        const showBrand = window.innerWidth <= 860 || p > 0.55;
        headerBrand.style.setProperty("--brand-opacity", showBrand ? "1" : "0");
        headerBrand.style.setProperty(
          "--brand-pe",
          showBrand ? "auto" : "none",
        );
        headerBrand.style.setProperty("--brand-ty", "0px");
        headerBrand.style.setProperty("--brand-scale", "1");
        headerBrand.style.setProperty("--dot-opacity", showBrand ? "1" : "0");
        headerBrand.style.setProperty("--dot-scale", "1");
        desktopNav.style.setProperty(
          "--nav-tx",
          `${(showBrand ? 0 : navCenterOffset).toFixed(2)}px`,
        );
        return;
      }

      const moveE = easeOutCubic(p);
      const targetScale = clamp(endH / startH, 0.14, 0.42);
      const curScale = lerp(1, targetScale, moveE);
      const curX = lerp(startLeft, endLeft, moveE);
      const curCenterY = lerp(startCenterY, endCenterY, moveE);
      const curTop = curCenterY - startH / 2;

      const flyerOpacity = 1 - clamp((p - 0.55) / 0.35, 0, 1);
      const brandP = easeInOutCubic(clamp((p - 0.5) / 0.42, 0, 1));
      const dotP = easeInOutCubic(clamp((p - 0.66) / 0.3, 0, 1));
      const navE = easeOutCubic(clamp(p / 0.9, 0, 1));
      const navTx = lerp(navCenterOffset, 0, navE);

      titleFlyer.style.transform = `translate3d(${curX.toFixed(2)}px, ${curTop.toFixed(2)}px, 0) scale(${curScale.toFixed(4)})`;
      const glow = Math.sin(Math.PI * clamp((p - 0.12) / 0.76, 0, 1));
      titleFlyer.style.filter =
        glow > 0.01
          ? `drop-shadow(0 0 ${(glow * 9).toFixed(1)}px rgba(36, 84, 198, ${(glow * 0.32).toFixed(3)}))`
          : "none";
      titleFlyer.style.opacity = flyerOpacity.toFixed(4);
      titleFlyer.style.visibility =
        flyerOpacity <= 0.005 ? "hidden" : "visible";

      headerBrand.style.setProperty("--brand-opacity", brandP.toFixed(4));
      headerBrand.style.setProperty(
        "--brand-pe",
        brandP > 0.35 ? "auto" : "none",
      );
      headerBrand.style.setProperty(
        "--brand-ty",
        `${((1 - brandP) * 4).toFixed(2)}px`,
      );
      headerBrand.style.setProperty(
        "--brand-scale",
        (0.94 + brandP * 0.06).toFixed(4),
      );
      headerBrand.style.setProperty("--dot-opacity", dotP.toFixed(4));
      headerBrand.style.setProperty(
        "--dot-scale",
        (0.45 + dotP * 0.55).toFixed(4),
      );
      desktopNav.style.setProperty("--nav-tx", `${navTx.toFixed(2)}px`);
    };

    const scheduleUpdate = () => {
      if (!ticking) {
        ticking = true;
        requestAnimationFrame(updateScrollMorph);
      }
    };

    if (!reducedMotion) {
      document.documentElement.classList.add("morph-ready");
    }

    const syncLayout = () => {
      if (!isMorphDisabled()) {
        headerBrand.style.setProperty("--brand-ty", "0px");
        headerBrand.style.setProperty("--brand-scale", "1");
        desktopNav.style.setProperty("--nav-tx", "0px");
      }
      measure();
      updateScrollMorph();
    };

    syncLayout();
    document.fonts?.ready.then(syncLayout);
    window.addEventListener("load", syncLayout, { passive: true });
    window.addEventListener("resize", syncLayout, { passive: true });
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
  }

  // 2. Terminal text-scramble hover effect on contacts
  const scrambleGlyphs = "01#/_[]<>";
  document.querySelectorAll(".contact-link").forEach((link) => {
    const nameEl = link.querySelector<HTMLElement>(".contact-name");
    if (!nameEl || reducedMotion) return;
    const originalText = nameEl.dataset.text || nameEl.textContent || "";
    let frameId = 0;

    link.addEventListener("mouseenter", () => {
      cancelAnimationFrame(frameId);
      let step = 0;
      const totalSteps = Math.max(10, originalText.length * 2);
      const tick = () => {
        step += 1;
        const revealed = Math.floor((step / totalSteps) * originalText.length);
        let out = "";
        for (let i = 0; i < originalText.length; i++) {
          const ch = originalText[i];
          if (i < revealed || ch === " " || ch === "@" || ch === ".") {
            out += ch;
          } else {
            out += scrambleGlyphs[(step + i * 3) % scrambleGlyphs.length];
          }
        }
        nameEl.textContent = out;
        if (step < totalSteps) {
          frameId = requestAnimationFrame(tick);
        } else {
          nameEl.textContent = originalText;
        }
      };
      frameId = requestAnimationFrame(tick);
    });

    link.addEventListener("mouseleave", () => {
      cancelAnimationFrame(frameId);
      nameEl.textContent = originalText;
    });
  });

  // 3. Interactive code-card & accessible video deck (inert prevents Tab leaks)
  const heroStage = document.getElementById("hero-stage");
  const codeStack = document.getElementById("code-stack");
  const heroCodeCard = document.getElementById("hero-code-card");
  const heroVideoCard = document.getElementById("hero-video-card");
  const heroVideoHint = document.getElementById("hero-video-hint");
  const heroVideoHintText = document.getElementById("hero-video-hint-text");
  const heroVideoEl = heroVideoCard?.querySelector<HTMLVideoElement>("video");
  const heroPlayerRoot = heroVideoCard?.querySelector<HTMLElement>(
    "[data-pixel-player]",
  );
  const heroBackBtn =
    heroVideoCard?.querySelector<HTMLButtonElement>("[data-player-back]");
  const codeRows = document.querySelectorAll(".code-row");
  const statusPos = document.getElementById("code-status-pos");

  if (codeStack && heroCodeCard && heroVideoCard) {
    let isVideoOpen = false;
    let isAnimating = false;

    const setVideoOpen = (open: boolean, restoreFocus = false) => {
      if (isAnimating || isVideoOpen === open) return;
      isAnimating = true;
      isVideoOpen = open;
      heroVideoHint?.setAttribute("aria-expanded", String(open));

      if (open) {
        codeStack.classList.add("is-shuffling-out");
        window.setTimeout(
          () => {
            codeStack.classList.remove("is-shuffling-out");
            codeStack.classList.add("is-video-open");
            heroVideoCard.removeAttribute("inert");
            heroVideoCard.setAttribute("aria-hidden", "false");
            heroCodeCard.setAttribute("inert", "");
            heroCodeCard.setAttribute("aria-hidden", "true");
            if (heroVideoHintText) {
              heroVideoHintText.textContent = "вернуть окно кода";
            }
            heroPlayerRoot?.focus({ preventScroll: true });
            heroVideoEl?.play().catch(() => {});
            isAnimating = false;
          },
          reducedMotion ? 0 : 240,
        );
      } else {
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(() => {});
        }
        heroVideoEl?.pause();
        codeStack.classList.add("is-shuffling-in");
        window.setTimeout(
          () => {
            codeStack.classList.remove("is-shuffling-in", "is-video-open");
            heroVideoCard.setAttribute("inert", "");
            heroVideoCard.setAttribute("aria-hidden", "true");
            heroCodeCard.removeAttribute("inert");
            heroCodeCard.setAttribute("aria-hidden", "false");
            if (heroVideoHintText) {
              heroVideoHintText.textContent = "кликни и посмотри видео";
            }
            if (restoreFocus) {
              heroCodeCard.focus({ preventScroll: true });
            }
            isAnimating = false;
          },
          reducedMotion ? 0 : 220,
        );
      }
    };

    heroCodeCard.addEventListener("click", () => {
      if (!isVideoOpen) setVideoOpen(true);
    });
    heroCodeCard.addEventListener("keydown", (e) => {
      if ((e.key === "Enter" || e.key === " ") && !isVideoOpen) {
        e.preventDefault();
        setVideoOpen(true);
      }
    });
    heroVideoHint?.addEventListener("click", () => {
      setVideoOpen(!isVideoOpen, isVideoOpen);
    });
    heroBackBtn?.addEventListener("click", (e) => {
      e.stopPropagation();
      setVideoOpen(false, true);
    });
  }

  if (codeRows.length > 0) {
    codeRows.forEach((row) => {
      row.addEventListener("mouseenter", () => {
        codeRows.forEach((r) => r.classList.remove("is-active"));
        row.classList.add("is-active");
        const ln = row.getAttribute("data-line") || "04";
        if (statusPos) statusPos.textContent = `Ln ${ln}, Col 03`;
      });
    });
  }

  if (heroStage && codeStack && !reducedMotion) {
    let targetX = 0;
    let targetY = 0;
    let curX = 0;
    let curY = 0;
    let stackFrameId = 0;

    const tickStack = () => {
      curX += (targetX - curX) * 0.08;
      curY += (targetY - curY) * 0.08;
      if (Math.abs(targetX - curX) < 0.05 && Math.abs(targetY - curY) < 0.05) {
        curX = targetX;
        curY = targetY;
        codeStack.style.setProperty("--mx", `${curX.toFixed(2)}px`);
        codeStack.style.setProperty("--my", `${curY.toFixed(2)}px`);
        stackFrameId = 0;
        return;
      }
      codeStack.style.setProperty("--mx", `${curX.toFixed(2)}px`);
      codeStack.style.setProperty("--my", `${curY.toFixed(2)}px`);
      stackFrameId = requestAnimationFrame(tickStack);
    };

    const scheduleStack = () => {
      if (!stackFrameId) {
        stackFrameId = requestAnimationFrame(tickStack);
      }
    };

    heroStage.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || window.innerWidth <= 860) return;
      const rect = heroStage.getBoundingClientRect();
      const nx = (e.clientX - rect.left) / rect.width - 0.5;
      const ny = (e.clientY - rect.top) / rect.height - 0.5;
      targetX = nx * 12;
      targetY = ny * 10;
      scheduleStack();
    });

    heroStage.addEventListener("pointerleave", () => {
      if (curX === 0 && curY === 0 && targetX === 0 && targetY === 0) return;
      targetX = 0;
      targetY = 0;
      scheduleStack();
    });
  }

  // 4. Interactive Team Marquee with Pause + Manual Prev/Next controls
  const teamMarquee = document.getElementById("team-marquee");
  const teamPrimarySet = document.getElementById("team-set-primary");
  const teamPrevBtn = document.getElementById("team-prev-btn");
  const teamNextBtn = document.getElementById("team-next-btn");
  const teamPauseBtn = document.getElementById("team-pause-btn");

  if (teamMarquee && teamPrimarySet) {
    let userPaused = reducedMotion;
    let hoverPaused = false;
    let isVisible = false;
    let manualCooldownUntil = 0;
    let lastTs = 0;
    let subpixel = 0;
    let loopW = 0;
    let marqueeFrameId = 0;
    const speedPxPerSec = 42;

    const measureLoopWidth = () => {
      loopW = teamPrimarySet.scrollWidth || 0;
    };

    const shouldRunMarquee = () =>
      isVisible && !userPaused && !hoverPaused && !document.hidden;

    const tickMarquee = (ts: number) => {
      if (!shouldRunMarquee()) {
        marqueeFrameId = 0;
        lastTs = 0;
        return;
      }

      if (!lastTs) lastTs = ts;
      const dt = Math.min(0.05, (ts - lastTs) / 1000);
      lastTs = ts;

      if (ts > manualCooldownUntil && loopW > 0) {
        subpixel += speedPxPerSec * dt;
        if (subpixel >= 1) {
          const whole = Math.floor(subpixel);
          subpixel -= whole;
          teamMarquee.scrollLeft += whole;
          if (teamMarquee.scrollLeft >= loopW) {
            teamMarquee.scrollLeft -= loopW;
          }
        }
      }

      marqueeFrameId = requestAnimationFrame(tickMarquee);
    };

    const syncMarquee = () => {
      if (shouldRunMarquee()) {
        if (loopW === 0) measureLoopWidth();
        if (!marqueeFrameId) {
          lastTs = 0;
          marqueeFrameId = requestAnimationFrame(tickMarquee);
        }
      } else if (marqueeFrameId) {
        cancelAnimationFrame(marqueeFrameId);
        marqueeFrameId = 0;
        lastTs = 0;
      }
    };

    const updatePauseUI = () => {
      if (!teamPauseBtn) return;
      teamPauseBtn.setAttribute("aria-pressed", String(userPaused));
      teamPauseBtn.setAttribute(
        "aria-label",
        userPaused
          ? "Возобновить автопрокрутку команды"
          : "Поставить автопрокрутку команды на паузу",
      );
      teamPauseBtn.classList.toggle("is-paused", userPaused);
      const icon = teamPauseBtn.querySelector(".team-pause-icon");
      const label = teamPauseBtn.querySelector(".team-pause-label");
      if (icon) icon.textContent = userPaused ? "▶" : "❚❚";
      if (label) label.textContent = userPaused ? "Играть" : "Пауза";
    };

    const stepScroll = (direction: -1 | 1) => {
      const card =
        teamPrimarySet.querySelector<HTMLElement>(".team-photo-slot");
      const step = card ? card.getBoundingClientRect().width + 18 : 240;
      const width = loopW || teamPrimarySet.scrollWidth || 0;
      loopW = width;
      manualCooldownUntil = performance.now() + 900;

      if (direction < 0 && teamMarquee.scrollLeft <= step && width > 0) {
        teamMarquee.scrollLeft += width;
      } else if (
        direction > 0 &&
        width > 0 &&
        teamMarquee.scrollLeft >= width
      ) {
        teamMarquee.scrollLeft -= width;
      }

      teamMarquee.scrollBy({
        left: direction * step * 1.5,
        behavior: reducedMotion ? "auto" : "smooth",
      });
    };

    teamPrevBtn?.addEventListener("click", () => stepScroll(-1));
    teamNextBtn?.addEventListener("click", () => stepScroll(1));
    teamPauseBtn?.addEventListener("click", () => {
      userPaused = !userPaused;
      updatePauseUI();
      syncMarquee();
    });

    teamMarquee.addEventListener("pointerenter", () => {
      hoverPaused = true;
      syncMarquee();
    });
    teamMarquee.addEventListener("pointerleave", () => {
      hoverPaused = false;
      syncMarquee();
    });
    teamMarquee.addEventListener("focusin", () => {
      hoverPaused = true;
      syncMarquee();
    });
    teamMarquee.addEventListener("focusout", () => {
      hoverPaused = false;
      syncMarquee();
    });
    teamMarquee.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        stepScroll(-1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepScroll(1);
      }
    });
    document.addEventListener("visibilitychange", syncMarquee);

    if ("ResizeObserver" in window) {
      const ro = new ResizeObserver(measureLoopWidth);
      ro.observe(teamPrimarySet);
    } else {
      window.addEventListener("resize", measureLoopWidth, { passive: true });
    }

    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver(
        (entries) => {
          isVisible = entries.some((entry) => entry.isIntersecting);
          syncMarquee();
        },
        { rootMargin: "100px 0px" },
      );
      io.observe(teamMarquee);
    } else {
      isVisible = true;
      syncMarquee();
    }

    updatePauseUI();
  }
}
