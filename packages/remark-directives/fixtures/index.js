const youtubeEmbed =
  'src="https://www.youtube-nocookie.com/embed/abcdefghijk"';
const rutubeEmbed =
  'src="https://rutube.ru/play/embed/0123456789abcdef0123456789abcdef"';
const allowedDirectives =
  "figure, video, audio, note, warning, spoiler";

const fixtures = [
  {
    id: "text/special-chars",
    expect: "html",
    markdown: "Обычный текст: x < y и {скобки}.",
    htmlIncludes: ["Обычный текст", "{скобки}"],
    htmlExcludes: ["<script"],
  },
  {
    id: "figure/basic",
    expect: "html",
    markdown:
      '::figure{src="/covers/card.svg" alt="Карта" caption="Подпись"}',
    htmlIncludes: [
      "<figure",
      "<img",
      'alt="Карта"',
      'src="/covers/card.svg"',
      "<figcaption>Подпись</figcaption>",
    ],
  },
  {
    id: "figure/https",
    expect: "html",
    markdown:
      '::figure{src="https://example.test/cover.svg" alt="Обложка" caption="Описание"}',
    htmlIncludes: [
      "<figure",
      "<img",
      'alt="Обложка"',
      'src="https://example.test/cover.svg"',
      "<figcaption>Описание</figcaption>",
    ],
  },
  {
    id: "audio/local",
    expect: "html",
    markdown: '::audio{src="/media/file.mp3"}',
    htmlIncludes: ["<audio", 'src="/media/file.mp3"'],
  },
  {
    id: "audio/nested",
    expect: "html",
    markdown: '::audio{src="/media/podcasts/ep-01.m4a"}',
    htmlIncludes: ["<audio", 'src="/media/podcasts/ep-01.m4a"'],
  },
  {
    id: "video/youtube-watch",
    expect: "html",
    markdown:
      '::video{src="https://www.youtube.com/watch?v=abcdefghijk"}',
    htmlIncludes: ["<iframe", youtubeEmbed],
  },
  {
    id: "video/youtube-short",
    expect: "html",
    markdown: '::video{src="https://youtu.be/abcdefghijk"}',
    htmlIncludes: ["<iframe", youtubeEmbed],
  },
  {
    id: "video/youtube-shorts",
    expect: "html",
    markdown:
      '::video{src="https://youtube.com/shorts/abcdefghijk"}',
    htmlIncludes: ["<iframe", youtubeEmbed],
  },
  {
    id: "video/youtube-embed",
    expect: "html",
    markdown: '::video{src="https://m.youtube.com/embed/abcdefghijk"}',
    htmlIncludes: ["<iframe", youtubeEmbed],
  },
  {
    id: "video/rutube",
    expect: "html",
    markdown:
      '::video{src="https://rutube.ru/video/0123456789abcdef0123456789abcdef/"}',
    htmlIncludes: ["<iframe", rutubeEmbed],
  },
  {
    id: "video/rutube-embed",
    expect: "html",
    markdown:
      '::video{src="https://rutube.ru/play/embed/0123456789abcdef0123456789abcdef"}',
    htmlIncludes: ["<iframe", rutubeEmbed],
  },
  {
    id: "video/vk-short",
    expect: "html",
    markdown: '::video{src="https://vk.com/video-42_12"}',
    htmlIncludes: [
      "<figure",
      "<iframe",
      "video_ext.php?oid=-42",
      "id=12",
      'href="https://vkvideo.ru/video-42_12"',
    ],
  },
  {
    id: "video/vk-embed-hash",
    expect: "html",
    markdown:
      '::video{src="https://vk.com/video_ext.php?oid=-42&id=12&hash=0123456789abcdef&autoplay=1"}',
    htmlIncludes: [
      "<iframe",
      "video_ext.php?oid=-42",
      "id=12",
      "hash=0123456789abcdef",
      'href="https://vkvideo.ru/video-42_12"',
    ],
    htmlExcludes: ["autoplay="],
  },
  {
    id: "video/vk-html-entity",
    expect: "html",
    markdown:
      '::video{src="https://vkvideo.ru/video_ext.php?oid=-42&amp;id=12&amp;hash=0123456789abcdef"}',
    htmlIncludes: [
      "<iframe",
      "video_ext.php?oid=-42",
      "id=12",
      "hash=0123456789abcdef",
    ],
  },
  {
    id: "container/note",
    expect: "html",
    markdown: ":::note\nПримечание\n:::",
    htmlIncludes: [
      "<aside",
      'class="note"',
      'aria-label="Примечание"',
    ],
  },
  {
    id: "container/warning",
    expect: "html",
    markdown: ":::warning\nВажно\n:::",
    htmlIncludes: ["<aside", 'class="warning"', 'aria-label="Важно"'],
  },
  {
    id: "container/spoiler",
    expect: "html",
    markdown: ":::spoiler[Ответ]\nТекст\n:::",
    htmlIncludes: [
      "<details",
      "<summary>Ответ</summary>",
      "Текст",
    ],
  },
  {
    id: "markdown/image",
    expect: "html",
    markdown: "![Альт-текст](/covers/card.svg)",
    htmlIncludes: [
      "<img",
      'alt="Альт-текст"',
      'src="/covers/card.svg"',
    ],
  },
  {
    id: "markdown/links",
    expect: "html",
    markdown:
      "[Ссылка](https://example.test/path) и [Почта](mailto:author@example.test)",
    htmlIncludes: [
      'href="https://example.test/path"',
      'href="mailto:author@example.test"',
    ],
  },
  {
    id: "markdown/code-html-escaped",
    expect: "html",
    markdown:
      "```\n<script>alert(1)</script>\n```\n\nИнлайн: `<img src=x onerror=alert(1)>`",
    htmlIncludes: ["alert(1)", "onerror=alert(1)"],
    htmlExcludes: ["<script", "<img"],
  },

  {
    id: "html/script-block",
    expect: "error",
    markdown: "<script>alert(1)</script>",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<script>alert(1)</script>",
  },
  {
    id: "html/script-inline",
    expect: "error",
    markdown: "Текст <script>alert(1)</script> ещё",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<script>",
  },
  {
    id: "html/img-onerror",
    expect: "error",
    markdown: "<img src=x onerror=alert(1)>",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<img src=x onerror=alert(1)>",
  },
  {
    id: "html/iframe",
    expect: "error",
    markdown: '<iframe src="https://evil.example"></iframe>',
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<iframe",
  },
  {
    id: "html/svg-onload",
    expect: "error",
    markdown: "<svg onload=alert(1)></svg>",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<svg onload=alert(1)>",
  },
  {
    id: "html/anchor-handlers",
    expect: "error",
    markdown:
      '<a href="javascript:alert(1)" onclick="alert(1)">x</a>',
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: 'onclick="alert(1)"',
  },
  {
    id: "html/bold",
    expect: "error",
    markdown: "Текст <b>жирный</b>",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<b>",
  },
  {
    id: "html/comment",
    expect: "error",
    markdown: "<!-- комментарий -->",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<!-- комментарий -->",
  },
  {
    id: "html/in-note",
    expect: "error",
    markdown: ":::note\n<img src=x onerror=alert(1)>\n:::",
    errorIncludes: "HTML в Markdown запрещён",
    errorFragment: "<img src=x onerror=alert(1)>",
  },

  {
    id: "url/javascript-link",
    expect: "error",
    markdown: "[ссылка](javascript:alert(1))",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "javascript:alert(1)",
  },
  {
    id: "url/uppercase-javascript",
    expect: "error",
    markdown: "[ссылка](JAVASCRIPT:alert(1))",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "JAVASCRIPT:alert(1)",
  },
  {
    id: "url/data-link",
    expect: "error",
    markdown: "[ссылка](data:text/html;base64,PHNjcmlwdD4=)",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "data:text/html;base64,PHNjcmlwdD4=",
  },
  {
    id: "url/vbscript-link",
    expect: "error",
    markdown: "[ссылка](vbscript:msgbox(1))",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "vbscript:msgbox(1)",
  },
  {
    id: "url/http-link",
    expect: "error",
    markdown: "[ссылка](http://example.test/)",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "http://example.test/",
  },
  {
    id: "url/protocol-relative",
    expect: "error",
    markdown: "[ссылка](//evil.example/path)",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "//evil.example/path",
  },
  {
    id: "url/javascript-image",
    expect: "error",
    markdown: "![Карта](javascript:alert(1))",
    errorIncludes: "Недопустимая ссылка",
    errorFragment: "javascript:alert(1)",
  },
  {
    id: "url/empty-image-alt",
    expect: "error",
    markdown: "![](/covers/card.svg)",
    errorIncludes: "Нужен alt",
    errorFragment: "![](/covers/card.svg)",
  },
  {
    id: "url/reference-image-empty-alt",
    expect: "error",
    markdown: "![][card]\n\n[card]: /covers/card.svg",
    errorIncludes: "Нужен alt",
    errorFragment: "![][card]",
  },
  {
    id: "url/figure-mailto",
    expect: "error",
    markdown:
      '::figure{src="MAILTO:a@example.test" alt="Карта" caption="Подпись"}',
    errorIncludes: "Недопустимый адрес картинки",
    errorFragment: "MAILTO:a@example.test",
  },
  {
    id: "url/figure-javascript",
    expect: "error",
    markdown:
      '::figure{src="javascript:alert(1)" alt="Карта" caption="Подпись"}',
    errorIncludes: "Недопустимый адрес картинки",
    errorFragment: "javascript:alert(1)",
  },
  {
    id: "figure/missing-alt",
    expect: "error",
    markdown: '::figure{src="/covers/card.svg" caption="Подпись"}',
    errorIncludes:
      "Проверьте синтаксис и атрибуты figure (src, alt, caption)",
    errorFragment: '::figure{src="/covers/card.svg" caption="Подпись"}',
  },
  {
    id: "figure/blank-alt",
    expect: "error",
    markdown:
      '::figure{src="/covers/card.svg" alt="   " caption="Подпись"}',
    errorIncludes:
      "Проверьте синтаксис и атрибуты figure (src, alt, caption)",
    errorFragment: '::figure{src="/covers/card.svg"',
  },
  {
    id: "figure/missing-caption",
    expect: "error",
    markdown: '::figure{src="/covers/card.svg" alt="Карта"}',
    errorIncludes:
      "Проверьте синтаксис и атрибуты figure (src, alt, caption)",
    errorFragment: '::figure{src="/covers/card.svg" alt="Карта"}',
  },

  {
    id: "directive/unknown-leaf",
    expect: "error",
    markdown: "::unknown",
    errorIncludes: `Неизвестная директива unknown. Допустимые: ${allowedDirectives}`,
    errorFragment: "::unknown",
  },
  {
    id: "directive/unknown-container",
    expect: "error",
    markdown: ":::unknown\nТекст\n:::",
    errorIncludes: `Неизвестная директива unknown. Допустимые: ${allowedDirectives}`,
    errorFragment: ":::unknown",
  },
  {
    id: "directive/leaf-note",
    expect: "error",
    markdown: "::note",
    errorIncludes: "Проверьте синтаксис и атрибуты note",
    errorFragment: "::note",
  },
  {
    id: "directive/container-attrs",
    expect: "error",
    markdown: ':::note{title="x"}\nТекст\n:::',
    errorIncludes: "Проверьте синтаксис и атрибуты note",
    errorFragment: ':::note{title="x"}',
  },
  {
    id: "spoiler/no-label",
    expect: "error",
    markdown: ":::spoiler\nТекст\n:::",
    errorIncludes: "Укажите заголовок спойлера",
    errorFragment: ":::spoiler",
  },
  {
    id: "spoiler/blank-label",
    expect: "error",
    markdown: ":::spoiler[ ]\nТекст\n:::",
    errorIncludes: "Укажите заголовок спойлера",
    errorFragment: ":::spoiler[ ]",
  },
  {
    id: "audio/javascript",
    expect: "error",
    markdown: '::audio{src="javascript:alert(1)"}',
    errorIncludes: "Укажите локальный аудиофайл в /media/",
    errorFragment: "javascript:alert(1)",
  },
  {
    id: "audio/https",
    expect: "error",
    markdown: '::audio{src="https://example.test/a.mp3"}',
    errorIncludes: "Укажите локальный аудиофайл в /media/",
    errorFragment: "https://example.test/a.mp3",
  },
  {
    id: "audio/traversal",
    expect: "error",
    markdown: '::audio{src="/media/../secret.mp3"}',
    errorIncludes: "Укажите локальный аудиофайл в /media/",
    errorFragment: "/media/../secret.mp3",
  },
  {
    id: "video/javascript",
    expect: "error",
    markdown: '::video{src="javascript:alert(1)"}',
    errorIncludes: "Недопустимый адрес видео",
    errorFragment: "javascript:alert(1)",
  },
  {
    id: "video/http",
    expect: "error",
    markdown: '::video{src="http://vk.com/video-1_2"}',
    errorIncludes: "Недопустимый адрес видео",
    errorFragment: "http://vk.com/video-1_2",
  },
  {
    id: "video/invalid-url",
    expect: "error",
    markdown: '::video{src="https://"}',
    errorIncludes: "Недопустимый адрес видео",
    errorFragment: '::video{src="https://"}',
  },
  {
    id: "video/foreign-host",
    expect: "error",
    markdown:
      '::video{src="https://youtube.com.example.org/watch?v=abcdefghijk"}',
    errorIncludes: "Нужна ссылка на ролик VK, Rutube или YouTube",
    errorFragment: "youtube.com.example.org",
  },
  {
    id: "video/credentials",
    expect: "error",
    markdown:
      '::video{src="https://user:pass@youtube.com/watch?v=abcdefghijk"}',
    errorIncludes: "Недопустимый адрес видео",
    errorFragment: "user:pass@youtube.com",
  },
  {
    id: "video/port",
    expect: "error",
    markdown:
      '::video{src="https://youtube.com:8443/watch?v=abcdefghijk"}',
    errorIncludes: "Недопустимый адрес видео",
    errorFragment: "youtube.com:8443",
  },
  {
    id: "video/missing-src",
    expect: "error",
    markdown: "::video",
    errorIncludes: "Проверьте синтаксис и атрибуты video (src)",
    errorFragment: "::video",
  },
  {
    id: "heading/h1",
    expect: "error",
    markdown: "# Заголовок",
    errorIncludes: "Заголовок страницы задаётся в title",
    errorFragment: "# Заголовок",
  },
].map((fixture) => Object.freeze(fixture));

export const markdownFixtures = Object.freeze(fixtures);
export const positiveFixtures = Object.freeze(
  markdownFixtures.filter((fixture) => fixture.expect === "html"),
);
export const negativeFixtures = Object.freeze(
  markdownFixtures.filter((fixture) => fixture.expect === "error"),
);
export default markdownFixtures;
