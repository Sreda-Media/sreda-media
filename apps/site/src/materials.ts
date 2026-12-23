import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { getCollection, type CollectionEntry } from "astro:content";
export type Material = CollectionEntry<"articles">["data"];
export function href(item: Material) {
  return (
    "/" +
    (item.kind === "video" ? "videos" : "articles") +
    "/" +
    item.slug +
    "/"
  );
}
export const date = new Intl.DateTimeFormat("ru-RU", {
  dateStyle: "long",
  timeZone: "Asia/Yekaterinburg",
});
export async function materials() {
  const entries = await getCollection("articles");
  const ids = new Set<string>();
  const slugs = new Set<string>();
  for (const { data } of entries) {
    if (ids.has(data.id)) throw new Error("Повторяется id " + data.id);
    ids.add(data.id);
    if (slugs.has(data.slug)) throw new Error("Повторяется slug " + data.slug);
    slugs.add(data.slug);
    if (data.cover && !existsSync(resolve("public", data.cover.path)))
      throw new Error("Нет обложки " + data.cover.path);
  }
  return entries.sort(
    (a, b) => Date.parse(b.data.published_at) - Date.parse(a.data.published_at),
  );
}
