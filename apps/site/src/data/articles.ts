import { getCollection, type CollectionEntry } from "astro:content";
import { articles as fallbackArticles, type ArticleItem } from "./site";

export interface ResolvedArticle extends ArticleItem {
  source: "collection" | "static";
  entry?: CollectionEntry<"articles">;
}

function stripMarkdown(raw: string): string {
  return raw
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/[*_~>]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function buildCollectionArticle(
  entry: CollectionEntry<"articles">,
  fallbackIndex: number,
): ResolvedArticle {
  const existing = fallbackArticles.find(
    (item) => item.slug === entry.data.slug,
  );
  const template =
    existing ?? fallbackArticles[fallbackIndex % fallbackArticles.length];
  const plainBody = stripMarkdown(entry.body ?? "");
  const excerpt =
    plainBody.length > 0
      ? plainBody.slice(0, 160) + (plainBody.length > 160 ? "…" : "")
      : (existing?.excerpt ?? "Материал редакции Среды.");

  return {
    slug: entry.data.slug,
    title: entry.data.title,
    rubricSlug: existing?.rubricSlug ?? "programming",
    rubricName: existing?.rubricName ?? "Программирование",
    category: existing?.category ?? "СТАТЬЯ",
    date: existing?.date ?? "Актуальный выпуск",
    readTime: existing?.readTime ?? "3 мин чтения",
    excerpt,
    lead: plainBody || existing?.lead || excerpt,
    visual: template.visual,
    coverImage: template.coverImage,
    coverAlt: entry.data.title,
    videoEmbedUrl: existing?.videoEmbedUrl,
    videoPlatformLabel: existing?.videoPlatformLabel,
    hasVideoFrame: existing?.hasVideoFrame,
    heroBadge: existing?.heroBadge ?? "MD",
    sections: existing?.sections ?? [],
    quote: existing?.quote,
    codeSnippet: existing?.codeSnippet,
    source: "collection",
    entry,
  };
}

/**
 * Returns articles for catalog views (homepage showcase, /articles, /rubrics).
 * Real Markdown entries from the content collection (excluding the technical
 * smoke-test article-001) appear first with their own slug, title, cover, and
 * excerpt so cards always open the exact same article.
 */
export async function getCatalogArticles(): Promise<ResolvedArticle[]> {
  const collectionEntries = await getCollection("articles");
  const realEntries = collectionEntries.filter(
    (entry) => entry.id !== "article-001",
  );

  const fromCollection = realEntries.map((entry, idx) =>
    buildCollectionArticle(entry, idx),
  );
  const collectionSlugs = new Set(fromCollection.map((item) => item.slug));

  const fromStatic: ResolvedArticle[] = fallbackArticles
    .filter((item) => !collectionSlugs.has(item.slug))
    .map((item) => ({ ...item, source: "static" }));

  return [...fromCollection, ...fromStatic];
}

/**
 * Returns every article that needs a generated /articles/[slug] page,
 * including all Markdown content-collection entries (even article-001)
 * plus static showcase articles without slug duplicates.
 */
export async function getAllArticleRoutes(): Promise<ResolvedArticle[]> {
  const collectionEntries = await getCollection("articles");
  const fromCollection = collectionEntries.map((entry, idx) =>
    buildCollectionArticle(entry, idx),
  );
  const collectionSlugs = new Set(fromCollection.map((item) => item.slug));

  const fromStatic: ResolvedArticle[] = fallbackArticles
    .filter((item) => !collectionSlugs.has(item.slug))
    .map((item) => ({ ...item, source: "static" }));

  return [...fromCollection, ...fromStatic];
}
