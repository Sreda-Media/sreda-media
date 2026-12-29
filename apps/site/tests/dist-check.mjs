import assert from "node:assert/strict";
import { access, readdir } from "node:fs/promises";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import sharp from "sharp";
import { rubrics } from "../src/catalog.ts";
import { ogValue, oneValue, readFeed, readPage } from "./metadata-output.mjs";

const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const origin = new URL(process.env.SITE_URL ?? "https://sreda.sielom.ru")
  .origin;
const absolute = (path) => new URL(path, origin).href;
const feedPath = (slug) => (slug ? `/rubrics/${slug}/rss.xml` : "/rss.xml");
const rubricPath = (slug) => `/rubrics/${slug}/`;

async function materialPaths() {
  const paths = [];
  for (const section of ["articles", "videos"]) {
    const entries = await readdir(join(dist, section), {
      withFileTypes: true,
    }).catch((error) => {
      if (error.code === "ENOENT") return [];
      throw error;
    });
    for (const entry of entries) {
      if (entry.isDirectory()) paths.push(`/${section}/${entry.name}/`);
    }
  }
  return paths;
}

async function checkMetadata(pathname, type, rubric) {
  const page = await readPage(dist, pathname);
  const { tags } = page;
  const canonical = oneValue(
    tags,
    ({ tagName, attrs }) => tagName === "link" && attrs.rel === "canonical",
    "href",
    "canonical link",
  );
  assert.equal(canonical, absolute(pathname), pathname);
  assert.equal(ogValue(tags, "url"), canonical, pathname);
  assert.equal(ogValue(tags, "type"), type, pathname);

  const description = oneValue(
    tags,
    ({ tagName, attrs }) => tagName === "meta" && attrs.name === "description",
    "content",
    "page description",
  );
  assert.equal(ogValue(tags, "description"), description, pathname);
  const title = oneValue(
    tags,
    ({ tagName }) => tagName === "title",
    null,
    "title",
  );
  const ogTitle = ogValue(tags, "title");
  if (type !== "website") assert.deepEqual(page.headings, [ogTitle], pathname);

  assert.equal(ogValue(tags, "site_name"), "Среда", pathname);
  const image = new URL(ogValue(tags, "image"));
  assert.equal(image.origin, origin, pathname);
  assert.match(image.pathname, /\.(png|jpe?g)$/i, pathname);
  const { format, width, height } = await sharp(
    join(dist, decodeURIComponent(image.pathname)),
  ).metadata();
  assert.ok(format === "png" || format === "jpeg", image.href);
  assert.equal(ogValue(tags, "image:type"), `image/${format}`, pathname);
  assert.equal(ogValue(tags, "image:width"), String(width), pathname);
  assert.equal(ogValue(tags, "image:height"), String(height), pathname);
  assert.equal(
    oneValue(
      tags,
      ({ tagName, attrs }) => tagName === "meta" && attrs.name === "twitter:card",
      "content",
      "twitter:card",
    ),
    "summary_large_image",
    pathname,
  );
  if (image.pathname === "/images/og-default.png") {
    assert.deepEqual([width, height], [1200, 630], image.href);
  }

  const actualFeeds = tags
    .filter(
      ({ tagName, attrs }) =>
        tagName === "link" &&
        attrs.rel === "alternate" &&
        attrs.type === "application/rss+xml",
    )
    .map(({ attrs }) => new URL(attrs.href, canonical).href);
  const expectedFeeds = [absolute(feedPath())];
  if (rubric) expectedFeeds.push(absolute(feedPath(rubric)));
  assert.deepEqual(actualFeeds.sort(), expectedFeeds.sort(), pathname);
  return { title, description, ogTitle, image: image.pathname };
}

test("generated pages expose canonical Open Graph metadata and RSS discovery", async () => {
  const titles = new Set();
  const knownPages = [
    ["/", "website"],
    ["/rubrics/", "website"],
    ...Object.keys(rubrics).map((slug) => [rubricPath(slug), "website", slug]),
  ];
  for (const [pathname, type, rubric] of knownPages) {
    const metadata = await checkMetadata(pathname, type, rubric);
    assert.ok(!titles.has(metadata.title), `Duplicate title at ${pathname}`);
    titles.add(metadata.title);
    assert.equal(metadata.image, "/images/og-default.png", pathname);
  }

  for (const pathname of await materialPaths()) {
    const page = await readPage(dist, pathname);
    const rubric = Object.keys(rubrics).find((slug) =>
      page.links.some(({ href }) => href === rubricPath(slug)),
    );
    assert.ok(rubric, `Missing rubric link at ${pathname}`);
    const type = pathname.startsWith("/articles/") ? "article" : "video.other";
    const metadata = await checkMetadata(pathname, type, rubric);
    assert.ok(!titles.has(metadata.title), `Duplicate title at ${pathname}`);
    titles.add(metadata.title);
    if (type === "article")
      assert.notEqual(metadata.image, "/images/og-default.png");
  }
});

test("general RSS lists every material once and rubric RSS filters the general feed", async () => {
  const general = await readFeed(dist, feedPath());
  assert.equal(general.link, absolute("/"));
  assert.equal(general.language, "ru");
  assert.equal(
    new Set(general.items.map(({ guid }) => guid)).size,
    general.items.length,
  );
  assert.deepEqual(
    general.items.map(({ link }) => link).sort(),
    (await materialPaths()).map(absolute).sort(),
  );
  const dates = general.items.map(({ pubDate }) => Date.parse(pubDate));
  assert.ok(dates.every(Number.isFinite), "Invalid RSS pubDate");
  assert.deepEqual(
    dates,
    dates.toSorted((a, b) => b - a),
  );
  for (const item of general.items) {
    const { pathname } = new URL(item.link);
    const { tags, links } = await readPage(dist, pathname);
    assert.equal(item.title, ogValue(tags, "title"), item.link);
    assert.equal(item.description, ogValue(tags, "description"), item.link);
    assert.ok(
      Object.entries(rubrics).some(
        ([slug, name]) =>
          item.category === name &&
          links.some(({ href }) => href === rubricPath(slug)),
      ),
      `Wrong RSS category for ${item.link}`,
    );
  }

  for (const [slug, name] of Object.entries(rubrics)) {
    const feed = await readFeed(dist, feedPath(slug));
    assert.equal(feed.link, absolute(rubricPath(slug)));
    assert.equal(feed.language, "ru");
    assert.deepEqual(
      feed.items,
      general.items.filter(({ category }) => category === name),
    );
  }
});

test("site ships favicons and apple touch icons", async () => {
  for (const icon of [
    "favicon.ico",
    "favicon.svg",
    "apple-touch-icon.png",
    "apple-touch-icon-precomposed.png",
  ]) {
    await access(join(dist, icon));
  }
});
