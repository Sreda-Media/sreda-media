import directive from "remark-directive";
import { visit } from "unist-util-visit";

const DIRECTIVE_FIELDS = Object.freeze({
  figure: Object.freeze(["src", "alt", "caption"]),
  video: Object.freeze(["src"]),
  audio: Object.freeze(["src"]),
  note: Object.freeze([]),
  warning: Object.freeze([]),
  spoiler: Object.freeze([]),
});

const AUDIO_SOURCE =
  /^\/media\/(?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_-]+\.(?:mp3|ogg|wav|m4a)$/;

const MAX_FRAGMENT_LENGTH = 80;

export function videoEmbed(source) {
  if (typeof source !== "string")
    throw new Error("Нужна ссылка на ролик VK, Rutube или YouTube");
  const raw = source.replace(/&amp;/g, "&");
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new Error("Недопустимый адрес видео: " + source);
  }
  const host = url.hostname.replace(/^www\./, "");
  const path = url.pathname;
  if (url.protocol !== "https:" || url.port || url.username || url.password)
    throw new Error("Недопустимый адрес видео: " + source);

  if (["youtube.com", "m.youtube.com", "youtu.be"].includes(host)) {
    const id =
      host === "youtu.be"
        ? path.slice(1)
        : path === "/watch"
          ? url.searchParams.get("v")
          : path.match(/^\/(?:embed|shorts)\/([^/]+)$/)?.[1];
    if (id && /^[\w-]{11}$/.test(id))
      return "https://www.youtube-nocookie.com/embed/" + id;
  }
  if (host === "rutube.ru") {
    const id = path.match(/^\/(?:video|play\/embed)\/([a-f0-9]{32})\/?$/i)?.[1];
    if (id) return "https://rutube.ru/play/embed/" + id;
  }
  if (["vk.com", "vkvideo.ru"].includes(host)) {
    // Сохраняем hash из официального кода вставки VK, если он выдан для ролика.
    if (path === "/video_ext.php") {
      const owner = url.searchParams.get("oid");
      const video = url.searchParams.get("id");
      const hash = url.searchParams.get("hash");
      if (
        owner &&
        /^-?\d+$/.test(owner) &&
        video &&
        /^\d+$/.test(video) &&
        (hash === null || /^[a-f0-9]{16}$/i.test(hash))
      ) {
        const params = new URLSearchParams({ oid: owner, id: video });
        if (hash) params.set("hash", hash);
        return "https://vkvideo.ru/video_ext.php?" + params;
      }
    }
    const match = path.match(/^\/video(-?\d+)_(\d+)\/?$/);
    if (match)
      return (
        "https://vkvideo.ru/video_ext.php?oid=" + match[1] + "&id=" + match[2]
      );
  }
  throw new Error("Нужна ссылка на ролик VK, Rutube или YouTube: " + source);
}

export function videoPlayer(source) {
  const embed = videoEmbed(source);
  const { hostname, searchParams } = new URL(embed);
  const vkHref =
    hostname === "vkvideo.ru"
      ? "https://vkvideo.ru/video" +
        searchParams.get("oid") +
        "_" +
        searchParams.get("id")
      : null;
  return { embed, vkHref };
}

function safeLink(value, allowMailto = true) {
  if (typeof value !== "string" || !value) return false;
  if (/[\s\\\u0000-\u001f]/.test(value) || value.startsWith("//")) return false;
  let url;
  try {
    url = new URL(value, "https://local.invalid");
  } catch {
    return false;
  }
  if (url.protocol === "https:") return true;
  return allowMailto && url.protocol === "mailto:";
}

function fileSource(file) {
  const value = file?.value;
  if (typeof value === "string") return value;
  if (value && typeof TextDecoder === "function") {
    try {
      return new TextDecoder().decode(value);
    } catch {
      return "";
    }
  }
  return "";
}

function directiveSource(node) {
  const marker = node.type === "containerDirective" ? ":::" : "::";
  const attributes =
    node.attributes && typeof node.attributes === "object"
      ? node.attributes
      : {};
  const pairs = Object.keys(attributes).map((key) => {
    const value = attributes[key];
    return typeof value === "string" ? `${key}="${value}"` : key;
  });
  return (
    marker +
    (typeof node.name === "string" ? node.name : "") +
    (pairs.length > 0 ? "{" + pairs.join(" ") + "}" : "")
  );
}

function nodeFragment(node, source) {
  const start = node?.position?.start?.offset;
  const end = node?.position?.end?.offset;
  if (
    typeof start === "number" &&
    typeof end === "number" &&
    start >= 0 &&
    end > start &&
    end <= source.length
  ) {
    return source.slice(start, end);
  }
  if (typeof node?.value === "string") return node.value;
  if (typeof node?.url === "string") return node.url;
  if (
    typeof node?.type === "string" &&
    node.type.endsWith("Directive") &&
    typeof node?.name === "string"
  )
    return directiveSource(node);
  if (typeof node?.alt === "string") return node.alt;
  return "";
}

function snippet(value) {
  const text = String(value ?? "")
    .replace(/\s+/g, " ")
    .trim();
  if (text.length <= MAX_FRAGMENT_LENGTH) return text;
  return text.slice(0, MAX_FRAGMENT_LENGTH - 1).trimEnd() + "…";
}

function textContent(node) {
  if (!node || typeof node !== "object") return "";
  if (typeof node.value === "string") return node.value;
  if (Array.isArray(node.children))
    return node.children.map((child) => textContent(child)).join("");
  return "";
}

function element(tagName, properties, text) {
  return {
    type: "element",
    tagName,
    properties,
    children: text ? [{ type: "text", value: text }] : [],
  };
}

export default function directives() {
  this.use(directive);
  return (tree, file) => {
    const source = fileSource(file);
    const fail = (target, reason) => {
      const fragment = snippet(nodeFragment(target, source));
      file.fail(
        fragment ? `${reason}: ${fragment}` : reason,
        target,
        "remark-directives",
      );
    };

    const imageDefinitions = new Set();
    visit(tree, "imageReference", (node) => {
      if (typeof node.identifier === "string")
        imageDefinitions.add(node.identifier);
    });

    visit(tree, (node) => {
      if (node.type === "html") fail(node, "HTML в Markdown запрещён");
      if (node.type === "heading" && node.depth === 1)
        fail(node, "Заголовок страницы задаётся в title");
      if (typeof node.url === "string" && node.url) {
        const imageSource =
          node.type === "image" ||
          (node.type === "definition" &&
            imageDefinitions.has(node.identifier));
        if (!safeLink(node.url, !imageSource))
          fail(node, "Недопустимая ссылка");
      }
      if (
        (node.type === "image" || node.type === "imageReference") &&
        (typeof node.alt !== "string" || !node.alt.trim())
      )
        fail(node, "Нужен alt");
      if (typeof node.type !== "string" || !node.type.endsWith("Directive"))
        return;

      const name = typeof node.name === "string" ? node.name : "";
      const attrs =
        node.attributes && typeof node.attributes === "object"
          ? node.attributes
          : {};
      if (!Object.prototype.hasOwnProperty.call(DIRECTIVE_FIELDS, name)) {
        fail(
          node,
          `Неизвестная директива ${name || "(без имени)"}. Допустимые: ${Object.keys(
            DIRECTIVE_FIELDS,
          ).join(", ")}`,
        );
      }
      const required = DIRECTIVE_FIELDS[name];
      const leaf = required.length > 0;
      const correctType =
        node.type === (leaf ? "leafDirective" : "containerDirective");
      const hasRequired = required.every(
        (key) => typeof attrs[key] === "string" && attrs[key].trim(),
      );
      const onlyAllowed = Object.keys(attrs).every((key) =>
        required.includes(key),
      );
      if (!correctType || !hasRequired || !onlyAllowed) {
        const syntax =
          required.length > 0
            ? required.join(", ")
            : "атрибуты не предусмотрены";
        fail(
          node,
          `Проверьте синтаксис и атрибуты ${name} (${syntax})`,
        );
      }

      const { src, alt, caption } = attrs;
      const data = (node.data = node.data || {});
      if (name === "figure") {
        if (!safeLink(src, false)) fail(node, "Недопустимый адрес картинки");
        data.hName = "figure";
        data.hChildren = [
          element("img", {
            src,
            alt,
            width: 1200,
            height: 675,
            loading: "lazy",
            decoding: "async",
          }),
          element("figcaption", {}, caption),
        ];
      } else if (name === "video") {
        data.hName = "iframe";
        try {
          const { embed, vkHref } = videoPlayer(src);
          data.hProperties = {
            src: embed,
            width: 960,
            height: 540,
            title: "Видеоплеер",
            loading: "lazy",
            allowFullScreen: true,
          };
          if (vkHref) {
            data.hName = "figure";
            data.hChildren = [
              element("iframe", data.hProperties),
              element("a", { href: vkHref }, "Открыть в VK Видео"),
            ];
            delete data.hProperties;
          }
        } catch (error) {
          fail(node, error instanceof Error ? error.message : String(error));
        }
      } else if (name === "audio") {
        if (!AUDIO_SOURCE.test(src))
          fail(node, "Укажите локальный аудиофайл в /media/");
        data.hName = "audio";
        data.hProperties = { src, controls: true, preload: "none" };
      } else if (name === "spoiler") {
        const label = Array.isArray(node.children)
          ? node.children[0]
          : undefined;
        if (!label?.data?.directiveLabel || !textContent(label).trim())
          fail(node, "Укажите заголовок спойлера");
        label.data.hName = "summary";
        data.hName = "details";
      } else {
        data.hName = "aside";
        data.hProperties = {
          className: [name],
          ariaLabel: name === "note" ? "Примечание" : "Важно",
        };
      }
    });
  };
}
