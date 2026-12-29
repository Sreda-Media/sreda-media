import { existsSync } from "node:fs";
import { resolve } from "node:path";
import type { rubrics } from "../catalog";

export interface PageMetadata {
  description?: string;
  ogTitle?: string;
  ogType?: "website" | "article" | "video.other";
  coverPath?: string;
  rubricId?: keyof typeof rubrics;
}

const defaultImage = "images/og-default.png";

export function coverNeedsRasterizing(path: string) {
  return !/\.(?:png|jpe?g)$/.test(path);
}

export function ogImagePath(coverPath?: string) {
  if (!coverPath) {
    if (!existsSync(resolve("public", defaultImage))) {
      throw new Error("Нет общего Open Graph изображения " + defaultImage);
    }
    return "/" + defaultImage;
  }
  if (coverNeedsRasterizing(coverPath)) {
    return "/images/og/" + coverPath + ".png";
  }
  return "/" + coverPath;
}
