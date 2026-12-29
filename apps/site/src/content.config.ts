import { defineCollection } from "astro:content";
import { glob } from "astro/loaders";
import { z } from "astro/zod";
import { videoEmbed } from "@sreda/remark-directives";
import { authors, rubrics } from "./catalog";

const text = z.string().trim().min(1);
const cover = z.strictObject({
  path: text.regex(/^(media|covers)\/[\w/-]+\.(svg|png|jpe?g|webp|avif)$/),
  alt: text,
});
const base = {
  title: text,
  schema_version: z.literal(1),
  slug: text.regex(/^[a-z0-9][a-z0-9-]*$/),
  id: text,
  rubric_id: z.enum(Object.keys(rubrics) as (keyof typeof rubrics)[]),
  author_ids: z
    .array(z.enum(Object.keys(authors) as (keyof typeof authors)[]))
    .min(1)
    .refine((ids) => new Set(ids).size === ids.length),
  published_at: z.iso.datetime({ offset: true }).regex(/T\d\d:\d\d:\d\d/),
};
const articles = defineCollection({
  loader: glob({
    base: "./src/content/articles",
    pattern: "**/*.md",
    // Разные файлы должны дойти до проверки уникальности публичного id.
    generateId: ({ entry }) => entry,
  }),
  schema: z.discriminatedUnion("kind", [
    z.strictObject({ ...base, kind: z.literal("article"), cover }),
    z.strictObject({
      ...base,
      kind: z.literal("video"),
      cover: cover.optional(),
      payload: z.strictObject({
        url: text.refine((url) => {
          try {
            return Boolean(videoEmbed(url));
          } catch {
            return false;
          }
        }, "Нужна ссылка на VK, Rutube или YouTube"),
        description: text,
      }),
    }),
  ]),
});
export const collections = { articles };
