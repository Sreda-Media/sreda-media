import { existsSync } from "node:fs";
import { resolve } from "node:path";
import sharp from "sharp";
import type { rubrics } from "../catalog";

export interface PageMetadata {
  description?: string;
  ogTitle?: string;
  ogType?: "website" | "article" | "video.other";
  coverPath?: string;
  rubricId?: keyof typeof rubrics;
}

export interface OgImageMetadata {
  path: string;
  type: "image/png" | "image/jpeg";
  width: number;
  height: number;
}

const defaultImage = "images/og-default.png";

export function coverNeedsRasterizing(path: string) {
  return !/\.(?:png|jpe?g)$/.test(path);
}

export async function rasterizeOgImage(source: string) {
  return sharp(resolve("public", source))
    .rotate()
    .resize({
      width: 1200,
      height: 630,
      fit: "inside",
      withoutEnlargement: true,
    })
    .png()
    .toBuffer({ resolveWithObject: true });
}

export async function ogImageMetadata(
  coverPath?: string,
): Promise<OgImageMetadata> {
  if (!coverPath) {
    if (!existsSync(resolve("public", defaultImage))) {
      throw new Error("Нет общего Open Graph изображения " + defaultImage);
    }
    return readRasterImageMetadata(defaultImage);
  }
  if (coverNeedsRasterizing(coverPath)) {
    const { info } = await rasterizeOgImage(coverPath);
    return {
      path: "/images/og/" + coverPath + ".png",
      type: "image/png",
      width: info.width,
      height: info.height,
    };
  }
  return readRasterImageMetadata(coverPath);
}

async function readRasterImageMetadata(
  relPath: string,
): Promise<OgImageMetadata> {
  const { format, width, height, orientation } = await sharp(
    resolve("public", relPath),
  ).metadata();
  const type =
    format === "jpeg"
      ? "image/jpeg"
      : format === "png"
        ? "image/png"
        : undefined;
  if (!type || !width || !height) {
    throw new Error("Некорректное Open Graph изображение " + relPath);
  }
  const rotated = orientation !== undefined && orientation >= 5;
  return {
    path: "/" + relPath,
    type,
    width: rotated ? height : width,
    height: rotated ? width : height,
  };
}
