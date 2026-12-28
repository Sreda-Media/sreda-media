import type { APIRoute } from "astro";
import { rssResponse } from "../lib/rss";
import { materials } from "../materials";

export const GET: APIRoute = async ({ site }) =>
  rssResponse(site, await materials());
