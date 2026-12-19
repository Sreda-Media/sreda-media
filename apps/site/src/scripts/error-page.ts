const KEYWORDS = new Set([
  "def",
  "return",
  "if",
  "elif",
  "else",
  "for",
  "while",
  "in",
  "import",
  "from",
  "as",
  "class",
  "try",
  "except",
  "with",
  "pass",
  "break",
  "continue",
  "and",
  "or",
  "not",
  "is",
  "lambda",
  "const",
  "let",
  "var",
  "function",
  "export",
]);

const BUILTINS = new Set([
  "print",
  "len",
  "range",
  "str",
  "int",
  "float",
  "list",
  "dict",
  "set",
  "input",
  "True",
  "False",
  "None",
  "console",
  "log",
]);

const SECRET_RE = /print\s*\(\s*["'«]\s*привет\s*,?\s*среда!?\s*["'»]\s*\)/i;
const TOKEN_RE =
  /(#[^\n]*|\/\/[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|«[^»\n]*»|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b|[()[\]{}=:.,+\-*/!<>]+)/g;

interface PixelParticle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  size: number;
  color: string;
  life: number;
  maxLife: number;
  gravity: number;
  kind: "burst" | "rain";
}

export function initErrorPage(): void {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const section = document.getElementById("nf-section");
  const layer = document.getElementById("nf-pixels");
  const defaultCode = section?.dataset.statusCode || "404";

  if (!reduced && layer) {
    const px = Array.from(layer.querySelectorAll<HTMLElement>(".nf-pixel"));

    window.addEventListener(
      "pointermove",
      (event: PointerEvent) => {
        const dx = (event.clientX / window.innerWidth - 0.5) * 2;
        const dy = (event.clientY / window.innerHeight - 0.5) * 2;
        px.forEach((el, i) => {
          const depth = (i % 4) + 1;
          el.style.setProperty("--px-x", `${(dx * depth * 6).toFixed(1)}px`);
          el.style.setProperty("--px-y", `${(dy * depth * 6).toFixed(1)}px`);
        });
      },
      { passive: true },
    );
  }

  const glyphs = "01#/_[]<>";
  document.querySelectorAll<HTMLElement>("[data-scramble]").forEach((el) => {
    const target = el.dataset.scramble || el.textContent || "";
    let frame = 0;
    let timer = 0;

    el.addEventListener("pointerenter", () => {
      window.clearInterval(timer);
      frame = 0;
      timer = window.setInterval(() => {
        el.textContent = target
          .split("")
          .map((ch, i) =>
            i < frame ? ch : glyphs[(i + frame) % glyphs.length],
          )
          .join("");
        frame += 1;
        if (frame > target.length) {
          window.clearInterval(timer);
          el.textContent = target;
          frame = 0;
        }
      }, 35);
    });

    el.addEventListener("pointerleave", () => {
      window.clearInterval(timer);
      el.textContent = target;
      frame = 0;
    });
  });

  // Interactive code editor + secret animation for print("Привет, Среда!")
  const textarea = document.getElementById(
    "nf-code-input",
  ) as HTMLTextAreaElement | null;
  const highlightPre = document.getElementById(
    "nf-highlight",
  ) as HTMLPreElement | null;
  const highlightCode = document.getElementById(
    "nf-highlight-code",
  ) as HTMLElement | null;
  const gutter = document.getElementById("nf-gutter");
  const statusPos = document.getElementById("nf-status-pos");
  const statusLang = document.getElementById("nf-status-lang");
  const resetBtn = document.getElementById(
    "nf-reset-btn",
  ) as HTMLButtonElement | null;
  const editorWindow = document.getElementById("nf-editor-window");
  const secretToast = document.getElementById("nf-secret-toast");
  const chip = document.getElementById("nf-chip");
  const codeHeading = document.getElementById("nf-title");
  const codeDigits = document.getElementById("nf-code-digits");
  const secretCanvas = document.getElementById(
    "nf-secret-canvas",
  ) as HTMLCanvasElement | null;

  if (!textarea || !highlightPre || !highlightCode || !gutter) return;

  const defaultChip = chip?.dataset.defaultChip || `ERR/${defaultCode}`;
  const initialValue = textarea.value;
  let hadSecret = false;
  let secretTimer = 0;
  let glitchTimer = 0;
  let canvasRaf = 0;

  const renderHighlight = (source: string) => {
    const frag = document.createDocumentFragment();
    const text = source.endsWith("\n") ? `${source} ` : source;
    let lastIndex = 0;
    TOKEN_RE.lastIndex = 0;

    let match: RegExpExecArray | null;
    while ((match = TOKEN_RE.exec(text)) !== null) {
      if (match.index > lastIndex) {
        frag.appendChild(
          document.createTextNode(text.slice(lastIndex, match.index)),
        );
      }

      const token = match[0];
      let cls = "";
      if (token.startsWith("#") || token.startsWith("//")) {
        cls = "tok-comment";
      } else if (
        token.startsWith('"') ||
        token.startsWith("'") ||
        token.startsWith("«")
      ) {
        cls = "tok-string";
      } else if (/^\d/.test(token)) {
        cls = "tok-number";
      } else if (KEYWORDS.has(token)) {
        cls = "tok-keyword";
      } else if (BUILTINS.has(token)) {
        cls = "tok-builtin";
      } else if (/^[()[\]{}=:.,+\-*/!<>]+$/.test(token)) {
        cls = "tok-punct";
      }

      if (cls) {
        const span = document.createElement("span");
        span.className = cls;
        span.textContent = token;
        frag.appendChild(span);
      } else {
        frag.appendChild(document.createTextNode(token));
      }

      lastIndex = match.index + token.length;
    }

    if (lastIndex < text.length) {
      frag.appendChild(document.createTextNode(text.slice(lastIndex)));
    }

    highlightCode.replaceChildren(frag);
  };

  const renderGutter = (source: string) => {
    const lineCount = Math.max(5, source.split("\n").length);
    const frag = document.createDocumentFragment();
    for (let i = 1; i <= lineCount; i += 1) {
      const span = document.createElement("span");
      span.textContent = String(i);
      frag.appendChild(span);
    }
    gutter.replaceChildren(frag);
  };

  const syncScroll = () => {
    highlightPre.scrollTop = textarea.scrollTop;
    highlightPre.scrollLeft = textarea.scrollLeft;
    gutter.scrollTop = textarea.scrollTop;
  };

  const updateCursorPos = () => {
    if (!statusPos) return;
    const pos = textarea.selectionStart ?? 0;
    const before = textarea.value.slice(0, pos);
    const lines = before.split("\n");
    const ln = lines.length;
    const col = lines[lines.length - 1].length + 1;
    statusPos.textContent = `Ln ${ln}, Col ${col}`;
  };

  const updateResetVisibility = () => {
    if (!resetBtn) return;
    resetBtn.hidden = textarea.value === initialValue;
  };

  const launchPixelFireworks = () => {
    if (reduced || !secretCanvas || !section || !editorWindow) return;
    const ctx = secretCanvas.getContext("2d");
    if (!ctx) return;

    window.cancelAnimationFrame(canvasRaf);

    const secRect = section.getBoundingClientRect();
    const winRect = editorWindow.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(1, Math.round(secRect.width));
    const height = Math.max(1, Math.round(secRect.height));

    secretCanvas.width = Math.round(width * dpr);
    secretCanvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const originX = winRect.left - secRect.left + winRect.width * 0.5;
    const originY = winRect.top - secRect.top + winRect.height * 0.42;

    const palette = [
      "#86f2d1",
      "#00e5ff",
      "#6ea0f5",
      "#2454c6",
      "#ff4d7d",
      "#ffffff",
    ];

    const particles: PixelParticle[] = [];

    for (let i = 0; i < 84; i += 1) {
      const angle = (Math.PI * 2 * i) / 84 + (Math.random() - 0.5) * 0.25;
      const speed = 2.6 + Math.random() * 7.8;
      particles.push({
        x: originX + (Math.random() - 0.5) * (winRect.width * 0.45),
        y: originY + (Math.random() - 0.5) * (winRect.height * 0.3),
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed - 2.4,
        size: [6, 8, 10, 12][i % 4],
        color: palette[i % palette.length],
        life: 0,
        maxLife: 48 + Math.floor(Math.random() * 44),
        gravity: 0.14 + Math.random() * 0.08,
        kind: "burst",
      });
    }

    for (let i = 0; i < 36; i += 1) {
      particles.push({
        x: Math.random() * width,
        y: -16 - Math.random() * 140,
        vx: (Math.random() - 0.5) * 0.8,
        vy: 2.4 + Math.random() * 3.8,
        size: [6, 8, 10][i % 3],
        color: palette[(i + 1) % palette.length],
        life: 0,
        maxLife: 90 + Math.floor(Math.random() * 45),
        gravity: 0.03,
        kind: "rain",
      });
    }

    const start = performance.now();
    const duration = 2900;

    const tick = (now: number) => {
      const elapsed = now - start;
      ctx.clearRect(0, 0, width, height);

      let alive = 0;
      for (const p of particles) {
        p.life += 1;
        if (p.life > p.maxLife) continue;
        alive += 1;

        p.x += p.vx;
        p.y += p.vy;
        p.vy += p.gravity;
        if (p.kind === "burst") {
          p.vx *= 0.985;
        }

        const t = p.life / p.maxLife;
        const alpha = t < 0.72 ? 1 : Math.max(0, 1 - (t - 0.72) / 0.28);
        const sx = Math.round(p.x / 2) * 2;
        const sy = Math.round(p.y / 2) * 2;

        ctx.globalAlpha = alpha;
        ctx.fillStyle = p.color;
        ctx.fillRect(sx, sy, p.size, p.size);
      }

      ctx.globalAlpha = 1;
      if (alive > 0 && elapsed < duration) {
        canvasRaf = window.requestAnimationFrame(tick);
      } else {
        ctx.clearRect(0, 0, width, height);
      }
    };

    canvasRaf = window.requestAnimationFrame(tick);
  };

  const triggerSecretAnimation = () => {
    window.clearTimeout(secretTimer);
    window.clearInterval(glitchTimer);

    section?.classList.remove("is-secret-active");
    void section?.offsetWidth;
    section?.classList.add("is-secret-active");

    if (secretToast) secretToast.hidden = false;
    if (chip) chip.textContent = "★ OK/200";
    if (statusLang) statusLang.textContent = "★ Привет, Среда!";

    launchPixelFireworks();

    if (!reduced && codeDigits && codeHeading) {
      const steps = ["40#", "2#4", "200", "200", "200", "200", "200", "40#"];
      let idx = 0;
      glitchTimer = window.setInterval(() => {
        if (idx < steps.length) {
          const val = steps[idx];
          codeDigits.textContent = val;
          codeHeading.setAttribute("data-text", val);
          idx += 1;
        } else {
          window.clearInterval(glitchTimer);
          codeDigits.textContent = defaultCode;
          codeHeading.setAttribute("data-text", defaultCode);
        }
      }, 260);
    }

    secretTimer = window.setTimeout(() => {
      section?.classList.remove("is-secret-active");
      if (secretToast) secretToast.hidden = true;
      if (chip) chip.textContent = defaultChip;
      if (statusLang) statusLang.textContent = "Python";
      if (codeDigits && codeHeading) {
        codeDigits.textContent = defaultCode;
        codeHeading.setAttribute("data-text", defaultCode);
      }
    }, 3200);
  };

  const syncAll = (checkSecret = true) => {
    const val = textarea.value;
    renderHighlight(val);
    renderGutter(val);
    syncScroll();
    updateCursorPos();
    updateResetVisibility();

    if (checkSecret) {
      const hasSecret = SECRET_RE.test(val);
      if (hasSecret && !hadSecret) {
        triggerSecretAnimation();
      }
      hadSecret = hasSecret;
    }
  };

  textarea.addEventListener("input", () => syncAll(true));
  textarea.addEventListener("scroll", syncScroll, { passive: true });
  textarea.addEventListener("click", updateCursorPos);
  textarea.addEventListener("keyup", updateCursorPos);
  textarea.addEventListener("select", updateCursorPos);

  textarea.addEventListener("keydown", (event) => {
    if (event.key === "Tab") {
      event.preventDefault();
      const start = textarea.selectionStart;
      const end = textarea.selectionEnd;
      const val = textarea.value;

      if (event.shiftKey) {
        const lineStart = val.lastIndexOf("\n", start - 1) + 1;
        if (val.slice(lineStart, lineStart + 2) === "  ") {
          textarea.value = val.slice(0, lineStart) + val.slice(lineStart + 2);
          textarea.selectionStart = Math.max(lineStart, start - 2);
          textarea.selectionEnd = Math.max(lineStart, end - 2);
          syncAll(true);
        }
      } else {
        textarea.value = `${val.slice(0, start)}  ${val.slice(end)}`;
        textarea.selectionStart = start + 2;
        textarea.selectionEnd = start + 2;
        syncAll(true);
      }
      return;
    }

    if (event.key === "Enter") {
      const pos = textarea.selectionStart;
      const val = textarea.value;
      const lineStart = val.lastIndexOf("\n", pos - 1) + 1;
      const lineEndIdx = val.indexOf("\n", pos);
      const currentLine = val.slice(
        lineStart,
        lineEndIdx === -1 ? val.length : lineEndIdx,
      );

      if (SECRET_RE.test(currentLine)) {
        triggerSecretAnimation();
      }

      const indentMatch = currentLine.match(/^(\s+)/);
      if (indentMatch && textarea.selectionStart === textarea.selectionEnd) {
        event.preventDefault();
        const extra = currentLine.trimEnd().endsWith(":") ? "  " : "";
        const insert = `\n${indentMatch[1]}${extra}`;
        textarea.value = `${val.slice(0, pos)}${insert}${val.slice(pos)}`;
        const nextPos = pos + insert.length;
        textarea.selectionStart = nextPos;
        textarea.selectionEnd = nextPos;
        syncAll(true);
      }
    }
  });

  resetBtn?.addEventListener("click", () => {
    textarea.value = initialValue;
    hadSecret = false;
    textarea.focus();
    textarea.selectionStart = textarea.value.length;
    textarea.selectionEnd = textarea.value.length;
    syncAll(false);
  });

  syncAll(false);
}
