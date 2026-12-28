# Публичная витрина Sreda Media

Статический сайт на Astro 7. Материалы лежат в [`src/content/articles`](src/content/articles), а коллекция и правила проверки полей определены в [`src/content.config.ts`](src/content.config.ts).

Стили собираются Tailwind CSS 4 через Vite по [ADR 0022](../../docs/adr/0022-tailwind-for-public-site.md). Общие переменные тем находятся в [`src/styles/index.css`](src/styles/index.css).

Для разработки нужны Node.js 22.23.4 или новее (поддерживаемая чётная версия) и pnpm 12.23.0. В ветке Node.js 24 для ESLint используйте 24.16.0 или новее. Выполняйте команды из корня репозитория.

```bash
pnpm install --frozen-lockfile
pnpm --filter site dev
```

Адрес для просмотра появится в терминале. Чтобы собрать статические страницы в `apps/site/dist`:

```bash
pnpm --filter site build
```

Команда `just build-site` сначала проверяет материалы, затем собирает сайт. Её использует CI.

Общая RSS-лента доступна по адресу `/rss.xml`, лента рубрики — по адресу `/rubrics/{slug}/rss.xml`. Сборка формирует абсолютные URL в RSS, canonical и Open Graph на основе `https://sreda.sielom.ru`. Для сборки на другом публичном домене задайте `SITE_URL` с HTTPS origin без пути. При проверке артефактов используйте то же значение.

После сборки выполните `pnpm --filter site test:dist`, чтобы проверить RSS и метатеги в `dist`. `just build-site` выполняет эту проверку перед упаковкой сайта.

Дополнительные сценарии с изменёнными материалами проверяет `pnpm --filter site exec node --test tests/metadata-fixtures.mjs`. Они собирают изолированные временные копии витрины.

Проверить код с ESLint можно командой `pnpm --filter site lint`. Для проверки форматирования используйте `pnpm --filter site format:check`, а для применения Prettier — `pnpm --filter site format`.

Сценарии #86 проверяются через `pnpm --filter site test` и `pnpm --filter site preview` после сборки. Откройте `/rubrics/` и выберите «История» с клавиатуры. Сначала идёт видео от 12 ноября, затем статья от 10 ноября. «Первый скрипт» относится к «Практике». [Памятка по вставкам](../../packages/remark-directives/README.md).
