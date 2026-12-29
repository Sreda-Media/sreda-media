const VOL_STORAGE_KEY = "sreda-player-volume";

const formatTime = (sec: number) => {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
};

const loadSavedVolume = () => {
  try {
    const raw = localStorage.getItem(VOL_STORAGE_KEY);
    if (raw !== null) {
      const parsed = Number(raw);
      if (Number.isFinite(parsed) && parsed >= 0 && parsed <= 1) {
        return parsed;
      }
    }
  } catch {
    // Хранилище недоступно: используем громкость по умолчанию.
  }
  return 1;
};

const saveVolume = (vol: number) => {
  try {
    localStorage.setItem(VOL_STORAGE_KEY, vol.toFixed(2));
  } catch {
    // Хранилище недоступно: громкость не сохраняется между визитами.
  }
};

interface PlayerController {
  root: HTMLElement;
  video: HTMLVideoElement | null;
  togglePlay: () => void;
  toggleMute: () => void;
  adjustVolume: (delta: number) => void;
  seekBy: (deltaSec: number) => void;
  backBtn: HTMLButtonElement | null;
}

interface PlayerWindow extends Window {
  __sredaPlayers?: PlayerController[];
  __sredaPlayerKeysBound?: boolean;
  __sredaLastFsExit?: number;
  __sredaLastActivePlayer?: HTMLElement | null;
}

export function initPixelVideoPlayers(): void {
  const win = window as PlayerWindow;

  if (!win.__sredaPlayers) {
    win.__sredaPlayers = [];
  }

  document
    .querySelectorAll<HTMLElement>("[data-pixel-player]")
    .forEach((root) => {
      if (root.dataset.bound === "1") return;
      root.dataset.bound = "1";

      const video = root.querySelector<HTMLVideoElement>("[data-video]");
      const bigPlay = root.querySelector<HTMLButtonElement>("[data-big-play]");
      const togglePlayBtn =
        root.querySelector<HTMLButtonElement>("[data-toggle-play]");
      const progress = root.querySelector<HTMLElement>("[data-progress]");
      const fill = root.querySelector<HTMLElement>("[data-progress-fill]");
      const knob = root.querySelector<HTMLElement>("[data-progress-knob]");
      const timeEl = root.querySelector<HTMLElement>("[data-time]");
      const muteBtn =
        root.querySelector<HTMLButtonElement>("[data-toggle-mute]");
      const volSlider = root.querySelector<HTMLElement>("[data-volume-slider]");
      const volFill = root.querySelector<HTMLElement>("[data-volume-fill]");
      const volKnob = root.querySelector<HTMLElement>("[data-volume-knob]");
      const volVal = root.querySelector<HTMLElement>("[data-volume-value]");
      const fsBtn = root.querySelector<HTMLButtonElement>("[data-toggle-fs]");
      const backBtn =
        root.querySelector<HTMLButtonElement>("[data-player-back]");

      const markActive = () => {
        win.__sredaLastActivePlayer = root;
      };

      root.addEventListener("pointerdown", markActive);

      if (!video) {
        win.__sredaPlayers?.push({
          root,
          video: null,
          togglePlay: () => {},
          toggleMute: () => {},
          adjustVolume: () => {},
          seekBy: () => {},
          backBtn,
        });
        return;
      }

      const initialVol = loadSavedVolume();
      let lastNonZeroVolume = initialVol > 0.02 ? initialVol : 0.7;
      video.volume = initialVol;
      if (initialVol === 0) {
        video.muted = true;
      }

      const syncVolume = () => {
        const effective = video.muted ? 0 : video.volume;
        const pct = Math.round(effective * 100);
        if (volFill) volFill.style.width = `${pct}%`;
        if (volKnob) volKnob.style.left = `${pct}%`;
        if (volVal) volVal.textContent = `${pct}%`;
        if (volSlider) {
          volSlider.setAttribute("aria-valuenow", String(pct));
          volSlider.setAttribute("title", `Громкость: ${pct}%`);
        }
        root.dataset.volLevel = pct === 0 ? "mute" : pct <= 45 ? "low" : "high";
        if (muteBtn) {
          muteBtn.setAttribute(
            "aria-label",
            pct === 0 ? "Включить звук" : "Выключить звук",
          );
          muteBtn.setAttribute(
            "title",
            pct === 0 ? "Включить звук (M)" : "Выключить звук (M)",
          );
        }
      };

      const setVolume = (next: number) => {
        const clamped = Math.max(0, Math.min(1, next));
        video.volume = clamped;
        if (clamped <= 0.01) {
          video.muted = true;
        } else {
          video.muted = false;
          lastNonZeroVolume = clamped;
        }
        saveVolume(video.muted ? 0 : clamped);
        syncVolume();
      };

      const toggleMute = () => {
        markActive();
        if (video.muted || video.volume <= 0.01) {
          video.muted = false;
          video.volume = lastNonZeroVolume > 0.02 ? lastNonZeroVolume : 0.7;
          saveVolume(video.volume);
        } else {
          lastNonZeroVolume = video.volume;
          video.muted = true;
          saveVolume(0);
        }
        syncVolume();
      };

      const syncState = () => {
        const playing = !video.paused && !video.ended;
        root.classList.toggle("is-playing", playing);
        if (togglePlayBtn) togglePlayBtn.textContent = playing ? "❚❚" : "▶";
        syncVolume();
      };

      const syncTime = () => {
        const dur = video.duration || 0;
        const cur = video.currentTime || 0;
        const pct = dur > 0 ? Math.min(100, (cur / dur) * 100) : 0;
        if (fill) fill.style.width = `${pct}%`;
        if (knob) knob.style.left = `${pct}%`;
        if (progress) {
          progress.setAttribute("aria-valuenow", String(Math.round(pct)));
        }
        if (timeEl) {
          timeEl.textContent = `${formatTime(cur)} / ${formatTime(dur)}`;
        }
      };

      const doToggle = () => {
        markActive();
        if (video.paused || video.ended) {
          video.play().catch(() => {});
        } else {
          video.pause();
        }
      };

      const seekBy = (deltaSec: number) => {
        if (!Number.isFinite(video.duration) || video.duration <= 0) return;
        markActive();
        video.currentTime = Math.max(
          0,
          Math.min(video.duration, video.currentTime + deltaSec),
        );
        syncTime();
      };

      bigPlay?.addEventListener("click", (e) => {
        e.stopPropagation();
        doToggle();
        root.focus({ preventScroll: true });
      });

      video.addEventListener("click", (e) => {
        e.stopPropagation();
        doToggle();
        root.focus({ preventScroll: true });
      });

      togglePlayBtn?.addEventListener("click", (e) => {
        e.stopPropagation();
        doToggle();
      });

      muteBtn?.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleMute();
      });

      const setVolumeAt = (clientX: number) => {
        if (!volSlider) return;
        const rect = volSlider.getBoundingClientRect();
        if (rect.width <= 0) return;
        const ratio = Math.max(
          0,
          Math.min(1, (clientX - rect.left) / rect.width),
        );
        setVolume(ratio);
      };

      let draggingVol = false;
      volSlider?.addEventListener("pointerdown", (e) => {
        e.stopPropagation();
        markActive();
        draggingVol = true;
        volSlider.classList.add("is-dragging");
        setVolumeAt(e.clientX);
      });
      window.addEventListener("pointermove", (e) => {
        if (draggingVol) setVolumeAt(e.clientX);
      });
      window.addEventListener("pointerup", () => {
        if (draggingVol) {
          draggingVol = false;
          volSlider?.classList.remove("is-dragging");
        }
      });

      volSlider?.addEventListener("keydown", (e) => {
        if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
          e.preventDefault();
          e.stopPropagation();
          setVolume((video.muted ? 0 : video.volume) - 0.1);
        } else if (e.key === "ArrowRight" || e.key === "ArrowUp") {
          e.preventDefault();
          e.stopPropagation();
          setVolume((video.muted ? 0 : video.volume) + 0.1);
        }
      });

      let wasFs = false;
      const syncFullscreen = () => {
        const isFs =
          document.fullscreenElement === root ||
          document.fullscreenElement === video;
        if (wasFs && !isFs) {
          win.__sredaLastFsExit = performance.now();
        }
        wasFs = isFs;
        root.classList.toggle("is-fullscreen", isFs);
        if (fsBtn) fsBtn.textContent = isFs ? "><" : "[ ]";
      };

      fsBtn?.addEventListener("click", (e) => {
        e.stopPropagation();
        markActive();
        if (document.fullscreenElement) {
          document.exitFullscreen().catch(() => {});
        } else if (root.requestFullscreen) {
          root.requestFullscreen().catch(() => {});
        } else {
          video.requestFullscreen?.().catch(() => {});
        }
      });

      document.addEventListener("fullscreenchange", syncFullscreen);

      const seekAt = (clientX: number) => {
        if (!progress || !video.duration) return;
        const rect = progress.getBoundingClientRect();
        if (rect.width <= 0) return;
        const ratio = Math.max(
          0,
          Math.min(1, (clientX - rect.left) / rect.width),
        );
        video.currentTime = ratio * video.duration;
        syncTime();
      };

      let draggingSeek = false;
      progress?.addEventListener("pointerdown", (e) => {
        e.stopPropagation();
        markActive();
        draggingSeek = true;
        seekAt(e.clientX);
      });
      window.addEventListener("pointermove", (e) => {
        if (draggingSeek) seekAt(e.clientX);
      });
      window.addEventListener("pointerup", () => {
        draggingSeek = false;
      });

      progress?.addEventListener("keydown", (e) => {
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          e.stopPropagation();
          seekBy(-5);
        } else if (e.key === "ArrowRight") {
          e.preventDefault();
          e.stopPropagation();
          seekBy(5);
        }
      });

      video.addEventListener("play", () => {
        markActive();
        syncState();
      });
      video.addEventListener("pause", syncState);
      video.addEventListener("ended", syncState);
      video.addEventListener("volumechange", syncVolume);
      video.addEventListener("loadedmetadata", syncTime);
      video.addEventListener("timeupdate", syncTime);

      syncState();
      syncTime();

      win.__sredaPlayers?.push({
        root,
        video,
        togglePlay: doToggle,
        toggleMute,
        adjustVolume: (delta: number) =>
          setVolume((video.muted ? 0 : video.volume) + delta),
        seekBy,
        backBtn,
      });
    });

  if (win.__sredaPlayerKeysBound) return;
  win.__sredaPlayerKeysBound = true;

  const isPlayerOpenAndVisible = (ctrl: PlayerController) => {
    if (!document.body.contains(ctrl.root)) return false;
    if (ctrl.root.closest('[aria-hidden="true"], [inert]')) return false;
    const rect = ctrl.root.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const isInViewport = (el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    const vh = window.innerHeight || 800;
    const visibleH = Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
    return visibleH >= Math.min(120, r.height * 0.35);
  };

  const resolveActivePlayer = (
    allowViewportFallback: boolean,
  ): PlayerController | null => {
    const list = (win.__sredaPlayers || []).filter(isPlayerOpenAndVisible);
    if (list.length === 0) return null;

    if (document.fullscreenElement) {
      const fsMatch = list.find(
        (c) =>
          document.fullscreenElement === c.root ||
          c.root.contains(document.fullscreenElement),
      );
      if (fsMatch) return fsMatch;
    }

    const active = document.activeElement;
    if (active) {
      const focusMatch = list.find((c) => c.root.contains(active));
      if (focusMatch) return focusMatch;
    }

    const playingMatch = list.find(
      (c) => c.video && !c.video.paused && !c.video.ended,
    );
    if (playingMatch) return playingMatch;

    const openBackMatch = list.find((c) => Boolean(c.backBtn));
    if (openBackMatch) return openBackMatch;

    if (win.__sredaLastActivePlayer) {
      const lastMatch = list.find(
        (c) => c.root === win.__sredaLastActivePlayer && isInViewport(c.root),
      );
      if (lastMatch) return lastMatch;
    }

    if (allowViewportFallback) {
      const visibleMatch = list.find((c) => isInViewport(c.root));
      if (visibleMatch) return visibleMatch;
    }

    return null;
  };

  document.addEventListener(
    "keydown",
    (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }

      const isSpace = e.code === "Space" || e.key === " ";
      const isEsc = e.key === "Escape";

      if (isSpace) {
        const focusedOutsideInteractive =
          target &&
          !target.closest("[data-pixel-player]") &&
          Boolean(
            target.closest("a, button, [role='button'], [role='slider']"),
          );
        if (focusedOutsideInteractive) return;

        const player = resolveActivePlayer(true);
        if (!player || !player.video) return;

        e.preventDefault();
        e.stopPropagation();
        if (!e.repeat) {
          player.togglePlay();
        }
        return;
      }

      if (isEsc) {
        if (document.fullscreenElement) {
          e.preventDefault();
          document.exitFullscreen().catch(() => {});
          return;
        }
        if (
          win.__sredaLastFsExit &&
          performance.now() - win.__sredaLastFsExit < 220
        ) {
          return;
        }

        const player = resolveActivePlayer(false);
        if (!player) return;

        if (player.backBtn) {
          e.preventDefault();
          e.stopPropagation();
          player.backBtn.click();
          return;
        }

        const focusedInside =
          document.activeElement &&
          player.root.contains(document.activeElement);
        if ((player.video && !player.video.paused) || focusedInside) {
          e.preventDefault();
          player.video?.pause();
          if (document.activeElement instanceof HTMLElement && focusedInside) {
            document.activeElement.blur();
          }
        }
        return;
      }

      const focusedOrFsPlayer = resolveActivePlayer(false);
      if (!focusedOrFsPlayer || !focusedOrFsPlayer.video) return;
      const isFocusedOrFs =
        Boolean(
          document.fullscreenElement &&
          (document.fullscreenElement === focusedOrFsPlayer.root ||
            focusedOrFsPlayer.root.contains(document.fullscreenElement)),
        ) ||
        Boolean(
          document.activeElement &&
          focusedOrFsPlayer.root.contains(document.activeElement),
        );
      if (!isFocusedOrFs) return;

      if (e.code === "KeyM" && !e.repeat) {
        e.preventDefault();
        focusedOrFsPlayer.toggleMute();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        focusedOrFsPlayer.adjustVolume(0.1);
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        focusedOrFsPlayer.adjustVolume(-0.1);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        focusedOrFsPlayer.seekBy(-5);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        focusedOrFsPlayer.seekBy(5);
      }
    },
    { capture: true },
  );
}
