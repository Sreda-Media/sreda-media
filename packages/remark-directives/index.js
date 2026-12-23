import directive from "remark-directive";
import { visit } from "unist-util-visit";

export function videoEmbed(source) {
  const url = new URL(source.replaceAll("&amp;", "&"));
  const host = url.hostname.replace(/^www\./, "");
  const path = url.pathname;
  if (url.protocol !== "https:" || url.port || url.username || url.password)
    throw new Error("Недопустимый адрес видео");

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
  throw new Error("Нужна ссылка на ролик VK, Rutube или YouTube");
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

function safeLink(value) {
  return (
    !/[\s\\\u0000-\u001f]/.test(value) &&
    !value.startsWith("//") &&
    ["https:", "mailto:"].includes(
      new URL(value, "https://local.invalid").protocol,
    )
  );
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
    visit(tree, (node) => {
      const fail = (message) => file.fail(message, node);
      if (node.type === "html") fail("HTML в Markdown запрещён");
      if (node.type === "heading" && node.depth === 1)
        fail("Заголовок страницы задаётся в title");
      if (node.url && !safeLink(node.url)) fail("Недопустимая ссылка");
      if (node.type === "image" && !node.alt?.trim()) fail("Нужен alt");
      if (!node.type.endsWith("Directive")) return;
      const { name, attributes: attrs = {} } = node;
      const fields = {
        figure: ["src", "alt", "caption"],
        video: ["src"],
        audio: ["src"],
        note: [],
        warning: [],
        spoiler: [],
      };
      if (!Object.hasOwn(fields, name)) fail("Неизвестная директива " + name);
      const required = fields[name];
      const leaf = required.length > 0;
      if (
        node.type !== (leaf ? "leafDirective" : "containerDirective") ||
        required.some((key) => !attrs[key]?.trim()) ||
        Object.keys(attrs).some((key) => !required.includes(key))
      )
        fail(
          "Проверьте синтаксис и атрибуты " +
            name +
            " (" +
            required.join(", ") +
            ")",
        );
      const { src, alt, caption } = attrs;
      const data = (node.data = {});
      if (name === "figure") {
        if (!safeLink(src) || src.startsWith("mailto:"))
          fail("Недопустимый адрес картинки");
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
          fail(error.message);
        }
      } else if (name === "audio") {
        if (!/^\/media\/[\w/-]+\.(mp3|ogg|wav|m4a)$/.test(src))
          fail("Укажите локальный аудиофайл в /media/");
        data.hName = "audio";
        data.hProperties = { src, controls: true, preload: "none" };
      } else if (name === "spoiler") {
        const label = node.children[0];
        if (!label?.data?.directiveLabel || !label.children.length)
          fail("Укажите заголовок спойлера");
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
