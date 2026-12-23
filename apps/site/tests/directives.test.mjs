import assert from "node:assert/strict";
import test from "node:test";
import { createMarkdownProcessor } from "@astrojs/markdown-remark";
import directives from "@sreda/remark-directives";

const md = await createMarkdownProcessor({ remarkPlugins: [directives] });
for (const [url, embed] of [
  [
    "https://vk.com/video_ext.php?oid=-42&id=12&hash=0123456789abcdef&autoplay=1",
    "https://vkvideo.ru/video_ext.php?oid=-42&#x26;id=12&#x26;hash=0123456789abcdef",
  ],
  [
    "https://vk.com/video-42_12",
    "https://vkvideo.ru/video_ext.php?oid=-42&#x26;id=12",
  ],
  [
    "https://rutube.ru/video/0123456789abcdef0123456789abcdef/",
    "https://rutube.ru/play/embed/0123456789abcdef0123456789abcdef",
  ],
  [
    "https://youtu.be/abcdefghijk",
    "https://www.youtube-nocookie.com/embed/abcdefghijk",
  ],
]) {
  test(url, async () => {
    const { code } = await md.render('::video{src="' + url + '"}');
    assert.ok(code.includes('src="' + embed + '"'), code);
  });
}
test("VK сохраняет hash из HTML и даёт прямую ссылку без параметров", async () => {
  const { code } = await md.render(
    `::video{src="https://vkvideo.ru/video_ext.php?oid=-42&amp;id=12&amp;hash=0123456789abcdef"}`,
  );
  assert.ok(code.includes("hash=0123456789abcdef"), code);
  assert.ok(
    code.includes(
      `href="https://vkvideo.ru/video-42_12">Открыть в VK Видео</a>`,
    ),
    code,
  );
});
test("Вставки статьи", async () => {
  const { code } =
    await md.render(`::figure{src="/covers/card.svg" alt="Карта" caption="Подпись"}

::audio{src="/media/file.mp3"}

:::spoiler[Ответ]
Текст
:::

:::note
Примечание
:::

:::warning
Важно
:::`);
  for (const fragment of [
    'alt="Карта"',
    "<figcaption>Подпись",
    "<audio",
    "<summary>Ответ",
    'class="note"',
    'class="warning"',
  ])
    assert.ok(code.includes(fragment), code);
});
for (const input of [
  "::unknown",
  '::figure{src="a.png" caption="Текст"}',
  '::video{src="https://youtube.com.example.org/watch?v=abcdefghijk"}',
  '::video{src="http://vk.com/video-1_2"}',
  "::note",
  '::audio{src="javascript:alert(1)"}',
  "<iframe></iframe>",
  "[ссылка](javascript:alert)",
]) {
  test("Отклоняет " + input, async () => assert.rejects(md.render(input)));
}
