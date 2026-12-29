import { rubrics } from "../catalog";
import { materialDescription } from "../lib/material-description";
import { date, href, materials } from "../materials";
import type { ArticleItem } from "./site";

export interface ResolvedArticle extends ArticleItem {
  href: string;
  source: "collection";
}

/**
 * Преобразует материалы контент-коллекции (ADR 0014) в карточки витрины.
 * Каждая карточка ведёт на реальную страницу материала с SEO-метаданными.
 */
export async function getCatalogArticles(): Promise<ResolvedArticle[]> {
  const entries = await materials();
  return entries.map((entry) => {
    const { data } = entry;
    const description = materialDescription(entry);
    return {
      slug: data.slug,
      title: data.title,
      rubricSlug: data.rubric_id,
      rubricName: rubrics[data.rubric_id],
      category: data.kind === "video" ? "ВИДЕО" : "СТАТЬЯ",
      date: date.format(new Date(data.published_at)),
      readTime: "3 мин чтения",
      excerpt: description,
      lead: description,
      visual: "review-diff" as const,
      coverImage: data.cover ? "/" + data.cover.path : "/covers/card.svg",
      coverAlt: data.cover?.alt ?? data.title,
      heroBadge: data.kind === "video" ? "VIDEO" : "MD",
      sections: [],
      href: href(data),
      source: "collection",
    };
  });
}
