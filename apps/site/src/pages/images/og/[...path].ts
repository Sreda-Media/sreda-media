import type { APIRoute, GetStaticPaths } from "astro";
import { resolve } from "node:path";
import sharp from "sharp";
import { coverNeedsRasterizing } from "../../../lib/open-graph";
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
  const image = await sharp(resolve("public", props.source))
    .rotate()
    .resize({
      width: 1200,
      height: 630,
      fit: "inside",
      withoutEnlargement: true,
    })
    .png()
    .toBuffer();
  return new Response(new Uint8Array(image), {
    headers: { "Content-Type": "image/png" },
  });
};
