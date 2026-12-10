# AGENTS — `apps/site`

Публичная статическая витрина Sreda Media (Astro SSG без UI-фреймворков). Сначала читай корневой `AGENTS.md` и `CONTRIBUTING.md`: они определяют маршрутизацию контекста, роли и порядок согласования. Этот файл уточняет их для `apps/site` и не отменяет принятые ADR.

## Границы

- Это `apps/site` — статическая витрина (`output: 'static'`, ADR 0001). Не подключай React, Vue, Svelte, `shadcn/ui` и тяжёлый клиентский JS без явного решения в ADR.
- Не импортируй ничего из `apps/cms-api` или `apps/cms-web`. Общие пакеты (`packages/remark-directives`, `packages/article-styles`) подключаются через pnpm workspace (ADR 0007, 0014).
- Используй Tailwind CSS 4 через плагин Vite по [ADR 0022](../../docs/adr/0022-tailwind-for-public-site.md). Общие значения тем храни в CSS-переменных витрины.

## MCP и инструменты

- Для сверки API, Content Collections, роутинга и конфигов Astro используй официальный **Astro Docs MCP** (`astro-docs`, настроен в `.vscode/mcp.json` -> `https://mcp.docs.astro.build/mcp`).
- **`shadcn/ui` MCP здесь не использовать** — он относится исключительно к `apps/cms-web` (React SPA).

## Идиомы современной вёрстки (контент-сайт и медиа)

- **Семантика и SEO-основа:** `<html lang="ru">`, структурные теги (`<header>`, `<main>`, `<nav>`, `<article>`, `<section>`, `<figure>`/`<figcaption>`, `<time datetime="...">`, `<footer>`), строго один `<h1>` на страницу и корректная иерархия `h1`–`h3`. На каждой странице — уникальные `<title>`, `<meta name="description">`, `<link rel="canonical">`, Open Graph (`SITE-13`) и `<link rel="alternate" type="application/rss+xml">` для RSS.
- **Типографика длинного чтения:** ширина текстовой колонки статьи `60–75ch`, плавная типографика через `clamp()`, `text-wrap: balance` для заголовков и `text-wrap: pretty` для абзацев, `overflow-wrap: break-word` против длинных URL/слов на `320 px`, `scroll-margin-top` у заголовков под якорные ссылки (чтобы шапка их не перекрывала).
- **Современная раскладка:** mobile-first (`320–430 px` без горизонтального скролла), CSS Grid / Flexbox, **`gap` на контейнере вместо `margin` на детях**, container queries (`@container`) для переиспользуемых карточек материалов, логические свойства (`margin-inline`, `padding-block`), `dvh` вместо `100vh` и CSS-переменные из `docs/design-system.md`.
- **Устойчивость к контенту из Markdown:** широкие таблицы и блоки `<pre><code>` обязаны прокручиваться внутри собственного контейнера (`overflow-x: auto`), не растягивая всю страницу на мобилке.
- **Производительность (LCP / CLS / слабый мобильный интернет):** явные `width`/`height` и `aspect-ratio` у всех изображений и видео-embed (`VK`, `Rutube`, `YouTube`) ради нулевого CLS; `fetchpriority="high"` (без `lazy`) для главной обложки статьи и `loading="lazy" decoding="async"` для медиа ниже первого экрана; `font-display: swap` для веб-шрифтов.
- **Доступность и охват:** skip-link («Перейти к содержанию»), видимый `:focus-visible`, контраст текста и контролов, осмысленный `alt` у изображений, `aria-label` у иконочных кнопок и уважение `prefers-reduced-motion`.
- **Безопасность Markdown:** без `set:html` для недоверенного контента, строгий allowlist embed-площадок (VK, Rutube, YouTube, ADR 0002).
