# AGENTS — `apps/site`

Публичная статическая витрина Sreda Media (Astro SSG без UI-фреймворков). Сначала читай корневой `AGENTS.md` и `CONTRIBUTING.md`: они определяют маршрутизацию контекста, роли и порядок согласования. Этот файл уточняет их для `apps/site` и не отменяет принятые ADR.

## Границы

- Это `apps/site` — статическая витрина (`output: 'static'`, ADR 0001). Не подключай React, Vue, Svelte, `shadcn/ui` и тяжёлый клиентский JS без явного решения в ADR.
- Не импортируй ничего из `apps/cms-api` или `apps/cms-web`. Общие пакеты (`packages/remark-directives`, `packages/article-styles`) подключаются через pnpm workspace (ADR 0007, 0014).
- Не добавляй Tailwind CSS в `apps/site`, пока это не согласовано отдельно (сейчас в `apps/site/package.json` чистый Astro + Prettier).

## MCP и инструменты

- Для сверки API, Content Collections, роутинга и конфигов Astro используй официальный **Astro Docs MCP** (`astro-docs`, настроен в `.vscode/mcp.json` -> `https://mcp.docs.astro.build/mcp`).
- **`shadcn/ui` MCP здесь не использовать** — он относится исключительно к `apps/cms-web` (React SPA).

## Идиомы современной вёрстки

- Семантический HTML5 (`<header>`, `<main>`, `<nav>`, `<article>`, `<section>`, `<time datetime="...">`, `<footer>`), один `<h1>` на страницу и корректная иерархия заголовков.
- Mobile-first адаптивность (`320–430 px` без горизонтального скролла), современная раскладка через CSS Grid / Flexbox, логические свойства и CSS-переменные из дизайн-токенов (`docs/design-system.md`).
- Доступность: явный `:focus-visible`, контраст текста и элементов управления, осмысленный `alt` у изображений и `aria-label` у иконочных кнопок.
- Безопасность Markdown: без `set:html` для недоверенного контента, строгий allowlist embed-площадок (VK, Rutube, YouTube, ADR 0002).
