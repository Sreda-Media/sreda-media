import type { CollectionEntry } from "astro:content";
import { rubrics } from "../catalog";
import { href } from "../materials";
import { materialDescription } from "./material-description";

const invalidXmlCharacter =
  /[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/u;

function escapeXml(value: string) {
  if (invalidXmlCharacter.test(value)) {
    throw new Error("RSS содержит символ, недопустимый в XML 1.0");
  }

  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;")
    .replaceAll("\r", "&#13;");
}

export function rssResponse(
  site: URL | undefined,
  entries: CollectionEntry<"articles">[],
  rubric?: keyof typeof rubrics,
) {
  if (!site) throw new Error("Для RSS укажите site в конфигурации Astro");

  const channelPath = rubric ? `/rubrics/${rubric}/` : "/";
  const title = rubric ? `${rubrics[rubric]} — Среда` : "Среда";
  const description = rubric
    ? `Материалы рубрики «${rubrics[rubric]}»`
    : "Новые материалы медиа «Среда»";
  const items = entries.map((entry) => {
    const { data } = entry;

    return `    <item>
      <title>${escapeXml(data.title)}</title>
      <link>${escapeXml(new URL(href(data), site).href)}</link>
      <guid isPermaLink="false">${escapeXml(data.id)}</guid>
      <pubDate>${new Date(data.published_at).toUTCString()}</pubDate>
      <description>${escapeXml(materialDescription(entry))}</description>
      <category>${escapeXml(rubrics[data.rubric_id])}</category>
    </item>`;
  });

  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>${escapeXml(title)}</title>
    <link>${escapeXml(new URL(channelPath, site).href)}</link>
    <description>${escapeXml(description)}</description>
    <language>ru</language>
    <atom:link href="${escapeXml(new URL(channelPath + "rss.xml", site).href)}" rel="self" type="application/rss+xml" />
${items.join("\n")}
  </channel>
</rss>
`;

  return new Response(xml, {
    headers: { "Content-Type": "application/rss+xml; charset=utf-8" },
  });
}
