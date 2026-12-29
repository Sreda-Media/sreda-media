import type { APIRoute, GetStaticPaths } from "astro";
import {
  coverNeedsRasterizing,
  rasterizeOgImage,
} from "../../../lib/open-graph";
import { materials } from "../../../materials";

export const getStaticPaths = (async () => {
  const paths = new Set<string>();
  for (const { data } of await materials()) {
    if (data.cover && coverNeedsRasterizing(data.cover.path)) {
      paths.add(data.cover.path);
    }
  }
  return Array.from(paths, (source) => ({
    params: { path: source + ".png" },
    props: { source },
  }));
}) satisfies GetStaticPaths;

export const GET: APIRoute = async ({ props }) => {
  const { data } = await rasterizeOgImage(props.source);
  return new Response(new Uint8Array(data), {
    headers: { "Content-Type": "image/png" },
  });
};
