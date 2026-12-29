import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
  cp,
  mkdir,
  mkdtemp,
  readFile,
  rm,
  writeFile,
} from "node:fs/promises";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createMarkdownProcessor } from "@astrojs/markdown-remark";
import directives from "@sreda/remark-directives";
import {
  negativeFixtures,
  positiveFixtures,
} from "@sreda/remark-directives/fixtures";

const site = fileURLToPath(new URL("../", import.meta.url));
const origin = "https://preview.example.test";
const md = await createMarkdownProcessor({ remarkPlugins: [directives] });

for (const fixture of positiveFixtures) {
  test(`рендерит ${fixture.id}`, async () => {
    const { code } = await md.render(fixture.markdown);
    for (const fragment of fixture.htmlIncludes)
      assert.ok(
        code.includes(fragment),
        `${fixture.id}: в HTML нет ${JSON.stringify(fragment)}\n${code}`,
      );
    for (const fragment of fixture.htmlExcludes ?? [])
      assert.ok(
        !code.includes(fragment),
        `${fixture.id}: в HTML не должно быть ${JSON.stringify(fragment)}\n${code}`,
      );
  });
}

for (const fixture of negativeFixtures) {
  test(`отклоняет ${fixture.id}`, async () => {
    await assert.rejects(
      () => md.render(fixture.markdown),
      (error) => {
        const text = String(error);
        assert.ok(
          text.includes(fixture.errorIncludes),
          `${fixture.id}: нет ${JSON.stringify(fixture.errorIncludes)}\n${text}`,
        );
        if (fixture.errorFragment)
          assert.ok(
            text.includes(fixture.errorFragment),
            `${fixture.id}: нет фрагмента ${JSON.stringify(fixture.errorFragment)}\n${text}`,
          );
        assert.equal(error.fatal, true, fixture.id);
        assert.ok(
          Number.isInteger(error.line) && error.line >= 1,
          `${fixture.id}: нет номера строки`,
        );
        assert.ok(
          Number.isInteger(error.column) && error.column >= 1,
          `${fixture.id}: нет номера колонки`,
        );
        if (fixture.errorLine !== undefined)
          assert.equal(error.line, fixture.errorLine, fixture.id);
        return true;
      },
    );
  });
}

test("диагностика содержит имя файла и фрагмент исходного Markdown", async () => {
  await assert.rejects(
    () =>
      md.render("<script>alert(1)</script>", {
        fileURL: pathToFileURL(join(site, "tests/negative-html.md")),
      }),
    (error) => {
      const text = String(error);
      assert.match(text, /negative-html\.md/);
      assert.match(text, /HTML в Markdown запрещён/);
      assert.match(text, /<script>alert\(1\)<\/script>/);
      return true;
    },
  );
});

const astroRequire = createRequire(import.meta.url);
const astroPackage = astroRequire.resolve("astro/package.json");
const astroManifest = JSON.parse(await readFile(astroPackage, "utf8"));
const astroBin = join(dirname(astroPackage), astroManifest.bin.astro);

async function fixtureProject(t) {
  // Временный проект внутри apps/site наследует node_modules по дереву каталогов:
  // это работает и в hoisted, и в isolated pnpm без symlink/junction.
  const project = await mkdtemp(join(site, ".tmp-directives-"));
  t.after(() => rm(project, { recursive: true, force: true }));
  const contentDir = join(project, "src/content/articles");
  const sourceContent = resolve(site, "src/content/articles");
  await cp(join(site, "src"), join(project, "src"), {
    recursive: true,
    filter: (source) => resolve(source) !== sourceContent,
  });
  await mkdir(contentDir, { recursive: true });
  await cp(join(site, "public"), join(project, "public"), {
    recursive: true,
  });
  for (const file of ["package.json", "astro.config.mjs", "tsconfig.json"]) {
    await cp(join(site, file), join(project, file));
  }
  return {
    contentDir,
    dist: join(project, "dist"),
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
    async build() {
      await rm(join(project, ".astro"), { recursive: true, force: true });
      const build = spawnSync(process.execPath, [astroBin, "build"], {
        cwd: project,
        encoding: "utf8",
        env: {
          ...process.env,
          ASTRO_TELEMETRY_DISABLED: "1",
          SITE_URL: origin,
        },
      });
      if (build.error) throw build.error;
      return {
        status: build.status,
        logs: `${build.stdout}\n${build.stderr}`,
      };
    },
  };
}

test("Astro-loader принимает безопасные директивы и отклоняет HTML и unsafe URL", async (t) => {
  const fixture = await fixtureProject(t);
  const article = {
    schema_version: 1,
    kind: "article",
    id: "directives-positive",
    slug: "directives-positive",
    title: "Статья с директивами",
    rubric_id: "history",
    author_ids: ["guest"],
    published_at: "2026-11-13T10:00:00+05:00",
    cover: {
      path: "covers/card.svg",
      alt: "Обложка статьи с директивами",
    },
  };

  await fixture.material(
    article,
    [
      "## Раздел",
      "",
      '::video{src="https://youtu.be/abcdefghijk"}',
      "",
      ":::note",
      "Примечание",
      ":::",
      "",
      '::figure{src="/covers/card.svg" alt="Карта" caption="Подпись"}',
    ].join("\n"),
    "positive",
  );
  let result = await fixture.build();
  assert.equal(result.status, 0, result.logs);
  const html = await readFile(
    join(fixture.dist, "articles", article.slug, "index.html"),
    "utf8",
  );
  assert.ok(
    html.includes(
      'src="https://www.youtube-nocookie.com/embed/abcdefghijk"',
    ),
    html,
  );
  assert.ok(html.includes('<aside class="note" aria-label="Примечание">'), html);
  assert.ok(html.includes("<figcaption>Подпись</figcaption>"), html);

  await rm(join(fixture.contentDir, "positive.md"));
  await fixture.material(
    article,
    [
      "<script>alert(1)</script>",
      "",
      "<img src=x onerror=alert(1)>",
      "",
      '<iframe src="https://evil.example"></iframe>',
    ].join("\n"),
    "negative-html",
  );
  result = await fixture.build();
  assert.ok(result.status > 0, result.logs);
  for (const fragment of [
    "negative-html.md",
    "HTML в Markdown запрещён",
    "<script>",
  ])
    assert.ok(
      result.logs.includes(fragment),
      `В логе сборки нет ${JSON.stringify(fragment)}:\n${result.logs}`,
    );

  await rm(join(fixture.contentDir, "negative-html.md"));
  await fixture.material(
    article,
    "[ссылка](javascript:alert(1))",
    "negative-url",
  );
  result = await fixture.build();
  assert.ok(result.status > 0, result.logs);
  for (const fragment of [
    "negative-url.md",
    "Недопустимая ссылка",
    "javascript:alert(1)",
  ])
    assert.ok(
      result.logs.includes(fragment),
      `В логе сборки нет ${JSON.stringify(fragment)}:\n${result.logs}`,
    );
});
