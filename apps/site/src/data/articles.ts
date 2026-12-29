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

const plural = new Intl.PluralRules("ru");

export function materialUnit(count: number) {
  switch (plural.select(count)) {
    case "one":
      return "материал";
    case "few":
      return "материала";
    default:
      return "материалов";
  }
}

export function catalogRubrics(articles: ResolvedArticle[]) {
  return (Object.keys(rubrics) as (keyof typeof rubrics)[]).map((slug) => {
    const name = rubrics[slug];
    const count = articles.filter((item) => item.rubricSlug === slug).length;
    return {
      slug,
      name,
      count,
      label: `${count} ${materialUnit(count)}`,
      description: `Материалы рубрики «${name}» медиа «Среда».`,
    };
  });
}
