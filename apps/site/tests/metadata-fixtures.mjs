import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
  cp,
  mkdir,
  mkdtemp,
  readFile,
  realpath,
  rm,
  stat,
  symlink,
  writeFile,
} from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { ogValue, readFeed, readPage } from "./metadata-output.mjs";

const site = fileURLToPath(new URL("../", import.meta.url));
const origin = "https://preview.example.test";
const feedPath = "/rss.xml";
const emptyFeedPath = "/rubrics/practice/rss.xml";
const fallbackPath = "/images/og-default.png";

async function fixtureProject(t) {
  // Give Astro its own cache and content directory while reusing installed packages.
  const project = await mkdtemp(join(tmpdir(), "sreda-site-metadata-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  const contentDir = join(project, "src/content/articles");
  const sourceContent = resolve(site, "src/content/articles");
  await cp(join(site, "src"), join(project, "src"), {
    recursive: true,
    filter: (source) => resolve(source) !== sourceContent,
  });
  await mkdir(contentDir, { recursive: true });
  await cp(join(site, "public"), join(project, "public"), { recursive: true });
  for (const file of ["package.json", "astro.config.mjs", "tsconfig.json"]) {
    await cp(join(site, file), join(project, file));
  }

  const manifest = JSON.parse(
    await readFile(join(site, "package.json"), "utf8"),
  );
  const installed = { ...manifest.dependencies, ...manifest.devDependencies };
  for (const dependency of Object.keys(installed)) {
    const target = await realpath(join(site, "node_modules", dependency));
    const link = join(project, "node_modules", dependency);
    await mkdir(dirname(link), { recursive: true });
    await symlink(target, link, "junction");
  }
  const astro = join(site, "node_modules/astro");
  const astroManifest = JSON.parse(
    await readFile(join(astro, "package.json"), "utf8"),
  );
  const runner = join(astro, astroManifest.bin.astro);
  return {
    dist: join(project, "dist"),
    publicDir: join(project, "public"),
    async material(data, body = "", filename = data.kind) {
      const frontmatter = Object.entries(data)
        .filter(([, value]) => value !== undefined)
        .map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
        .join("\n");
      await writeFile(
        join(contentDir, `${filename}.md`),
        `---\n${frontmatter}\n---\n\n${body}\n`,
      );
    },
    build(errorPattern) {
      const build = spawnSync(process.execPath, [runner, "build"], {
        cwd: project,
        encoding: "utf8",
        env: {
          ...process.env,
          ASTRO_TELEMETRY_DISABLED: "1",
          SITE_URL: origin,
        },
      });
      if (build.error) throw build.error;
      const logs = `${build.stdout}\n${build.stderr}`;
      if (errorPattern) {
        assert.ok(build.status > 0, logs);
        assert.match(logs, errorPattern);
      } else {
        assert.equal(build.status, 0, logs);
      }
    },
  };
}

test("RSS preserves escaped content and stable GUID across a renamed video URL", async (t) => {
  const fixture = await fixtureProject(t);
  const video = {
    schema_version: 1,
    kind: "video",
    id: "fixture-video<&>",
    slug: "old-slug",
    title: 'Заголовок «A & B» <"C">',
    rubric_id: "history",
    author_ids: ["guest"],
    published_at: "2026-11-12T13:00:00+05:00",
    cover: { path: "covers/card.svg", alt: "Обложка тестового видео" },
    payload: {
      url: "https://youtu.be/abcdefghijk",
      description: 'Описание <превью> & "цитата"',
    },
  };
  const article = {
    schema_version: 1,
    kind: "article",
    id: "fixture-article",
    slug: "fixture-article",
    title: "Тест статьи",
    rubric_id: "history",
    author_ids: ["guest"],
    published_at: "2026-11-10T12:00:00+05:00",
    cover: { path: "covers/card.svg", alt: "Обложка тестовой статьи" },
  };
  const articleDescription = "Первый абзац с выделением и ссылкой.";
  await fixture.material(
    article,
    "## Заголовок\n\nПервый абзац с **выделением** и [ссылкой](https://example.test/).",
  );
  const coverless = {
    ...video,
    id: "fixture-video-coverless",
    slug: "fixture-video-coverless",
    title: "Видео без обложки",
    cover: undefined,
    published_at: "2026-11-09T12:00:00+05:00",
  };
  await fixture.material(coverless, "", "coverless");
  await fixture.material(video);
  fixture.build();
  const before = await readFeed(fixture.dist, feedPath);
  assert.deepEqual(
    before.items.map(({ guid }) => guid),
    [video.id, article.id, coverless.id],
  );
  assert.deepEqual(before.items[0], {
    guid: video.id,
    title: video.title,
    description: video.payload.description,
    link: `${origin}/videos/${video.slug}/`,
    pubDate: new Date(video.published_at).toUTCString(),
    category: "История",
  });
  assert.equal(before.items[1].description, articleDescription);
  assert.deepEqual((await readFeed(fixture.dist, emptyFeedPath)).items, []);

  const { tags } = await readPage(fixture.dist, `/videos/${video.slug}/`);
  assert.equal(ogValue(tags, "type"), "video.other");
  assert.equal(ogValue(tags, "title"), video.title);
  assert.equal(ogValue(tags, "description"), video.payload.description);
  assert.equal(ogValue(tags, "url"), before.items[0].link);
  const image = new URL(ogValue(tags, "image"));
  assert.equal(image.origin, origin);
  assert.match(image.pathname, /\.png$/);
  assert.notEqual(image.pathname, fallbackPath);
  assert.ok((await stat(join(fixture.dist, image.pathname))).isFile());

  const articlePage = await readPage(
    fixture.dist,
    `/articles/${article.slug}/`,
  );
  assert.equal(ogValue(articlePage.tags, "description"), articleDescription);
  const coverlessPage = await readPage(
    fixture.dist,
    `/videos/${coverless.slug}/`,
  );
  assert.equal(ogValue(coverlessPage.tags, "image"), origin + fallbackPath);

  await fixture.material({ ...video, slug: "new-slug" });
  fixture.build();
  const after = await readFeed(fixture.dist, feedPath);
  assert.deepEqual(after.items, [
    {
      ...before.items[0],
      link: `${origin}/videos/new-slug/`,
    },
    ...before.items.slice(1),
  ]);

  await fixture.material({
    ...video,
    cover: { ...video.cover, path: "covers/nonexistent.svg" },
  });
  fixture.build(/covers\/nonexistent\.svg/);
});

test("Astro refuses to build with the required social preview image missing", async (t) => {
  const fixture = await fixtureProject(t);
  await rm(join(fixture.publicDir, fallbackPath));
  fixture.build(/og-default\.png/);
});
