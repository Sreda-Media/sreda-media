import type { APIRoute, InferGetStaticPropsType } from "astro";
import { rubrics } from "../../../catalog";
import { rssResponse } from "../../../lib/rss";
import { materials } from "../../../materials";

export async function getStaticPaths() {
  const entries = await materials();

  return (Object.keys(rubrics) as (keyof typeof rubrics)[]).map((slug) => ({
    params: { slug },
    props: {
      entries: entries.filter(({ data }) => data.rubric_id === slug),
      slug,
    },
  }));
}

export const GET: APIRoute<InferGetStaticPropsType<typeof getStaticPaths>> = ({
  site,
  props,
}) => rssResponse(site, props.entries, props.slug);
