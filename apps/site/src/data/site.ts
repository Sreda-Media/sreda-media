export interface RubricItem {
  slug: string;
  count: number;
  label: string;
  name: string;
  description: string;
  tag: string;
}

export interface ArticleItem {
  slug: string;
  title: string;
  rubricSlug: string;
  rubricName: string;
  category: "ЛОНГРИД" | "ВИДЕО" | "СТАТЬЯ" | "ПОДКАСТ";
  date: string;
  readTime: string;
  excerpt: string;
  lead: string;
  visual: "git-graph" | "mvp-waves" | "review-diff";
  coverImage: string;
  coverAlt: string;
  videoSrc?: string;
  videoEmbedUrl?: string;
  videoPlatformLabel?: string;
  hasVideoFrame?: boolean;
  heroBadge: string;
  sections: { heading: string; paragraphs: string[] }[];
  quote?: { text: string; author: string };
  codeSnippet?: { filename: string; lines: string[] };
}

export interface TeamMemberCard {
  index: string;
  name: string;
  role: string;
  tag: string;
  avatar: string;
  alt: string;
}

export interface ContactItem {
  index: string;
  name: string;
  handle: string;
  tag: string;
  href: string;
  external?: boolean;
}

export const rubrics: RubricItem[] = [
  {
    slug: "programming",
    count: 12,
    label: "12 материалов",
    name: "Программирование",
    description:
      "Архитектура, код-ревью, разборы продакшн-кейсов и инженерные практики без воды.",
    tag: "CODE",
  },
  {
    slug: "career",
    count: 7,
    label: "7 материалов",
    name: "Карьера",
    description:
      "Первые стажировки, технические собеседования, рост в команде и честные истории перехода в IT.",
    tag: "PATH",
  },
  {
    slug: "hardware",
    count: 5,
    label: "5 материалов",
    name: "Железо",
    description:
      "Рабочие станции, ноутбуки для разработки, микроконтроллеры и настройка окружения.",
    tag: "HW",
  },
  {
    slug: "media",
    count: 4,
    label: "4 материала",
    name: "Медиа",
    description:
      "Как делать технические тексты, видео и визуальные системы, которые хочется дочитывать.",
    tag: "EDIT",
  },
  {
    slug: "study",
    count: 6,
    label: "6 материалов",
    name: "Учёба",
    description:
      "Пет-проекты, хакатоны, алгоритмы и способы учиться разработке на реальных задачах.",
    tag: "LAB",
  },
  {
    slug: "podcasts",
    count: 3,
    label: "3 материала",
    name: "Подкасты",
    description:
      "Разговоры с разработчиками, дизайнерами и тимлидами о проектах, ошибках и инструментах.",
    tag: "AUDIO",
  },
];

export const articles: ArticleItem[] = [
  {
    slug: "48-hours-hackathon",
    title: "48 часов, одна команда и тысячи строк кода",
    rubricSlug: "programming",
    rubricName: "Программирование",
    category: "ЛОНГРИД",
    date: "21 мая 2025",
    readTime: "7 мин чтения",
    excerpt:
      "Как устроен хакатон изнутри: от первой идеи до рабочего прототипа, который не стыдно показать.",
    lead: "За двое суток на хакатоне команда проходит путь, который в обычной разработке занимает месяцы: выбор задачи, быстрые компромиссы, бессонная сборка и питч перед жюри.",
    visual: "git-graph",
    coverImage: "/media/photo-surctf.jpg",
    coverAlt: "Команда на SurCTF 2025 с дипломом",
    hasVideoFrame: true,
    videoEmbedUrl: "https://youtube.com/@sreda_online_official3",
    videoPlatformLabel: "YouTube / VK Видео",
    heroBadge: "48H",
    sections: [
      {
        heading: "Первые три часа решают половину успеха",
        paragraphs: [
          "Главная ошибка на старте — сразу открывать редактор и писать код до того, как все одинаково поняли продукт. Команды, которые доходят до сильного демо, сначала фиксируют один главный пользовательский сценарий и вычёркивают всё лишнее.",
          "Вместо идеальной архитектуры на вырост достаточно договориться о контракте API и разделить ответственность: кто держит бэкенд, кто собирает интерфейс, а кто готовит данные и презентацию.",
        ],
      },
      {
        heading: "Когда время на исходе — режь скоуп",
        paragraphs: [
          "К середине вторых суток почти всегда выясняется, что часть фич не успевает доехать до релиза. В этот момент важно не пытаться починить всё одновременно, а заморозить стабильную ветку `main` и проверить основной сценарий от начала до конца.",
          "Рабочее демо с тремя надёжными экранами всегда выигрывает у огромного проекта, который падает на первом клике во время выступления.",
        ],
      },
    ],
    quote: {
      text: "«Рабочий прототип важнее идеального плана — но только если план был зафиксирован до первой строчки кода».",
      author: "Из заметок участников хакатона Среды",
    },
    codeSnippet: {
      filename: "hackathon.sh",
      lines: [
        "git checkout -b feat/prototype",
        "pnpm build && pnpm preview",
        "# freeze scope 4 hours before pitch",
        "git merge --no-ff feat/prototype",
      ],
    },
  },
  {
    slug: "what-is-mvp",
    title: "Что такое MVP, если объяснять на пальцах",
    rubricSlug: "study",
    rubricName: "Учёба",
    category: "ВИДЕО",
    date: "18 мая 2025",
    readTime: "5 мин чтения",
    excerpt:
      "Разбираем, чем минимально жизнеспособный продукт отличается от сырого черновика и как проверить гипотезу за выходные.",
    lead: "MVP часто путают с недоделанной версией сайта. На деле это самый короткий способ проверить, нужна ли ваша идея реальным людям.",
    visual: "mvp-waves",
    coverImage: "/media/photo-pitch.jpg",
    coverAlt: "Защита и обсуждение проекта клуба",
    hasVideoFrame: true,
    videoEmbedUrl: "https://youtube.com/@sreda_online_official3",
    videoPlatformLabel: "YouTube / VK Видео",
    heroBadge: "MVP",
    sections: [
      {
        heading: "Одна гипотеза — один сценарий",
        paragraphs: [
          "Хороший MVP отвечает на один конкретный вопрос: готовы ли пользователи совершить целевое действие. Всё, что не помогает проверить эту гипотезу — сложные настройки, кастомные профили и второстепенные экраны — уходит в бэклог.",
          "Зато тот единственный сценарий, ради которого запускается продукт, должен работать предсказуемо и понятно без пояснений разработчика.",
        ],
      },
      {
        heading: "Как собирать обратную связь",
        paragraphs: [
          "После первого запуска важнее смотреть на реальное поведение людей, чем спрашивать «вам понравилось?». Зафиксируйте, где пользователь споткнулся, что проигнорировал и о чём спросил сам.",
        ],
      },
    ],
    quote: {
      text: "«MVP — это не урезанный продукт, а самый быстрый эксперимент с честным результатом».",
      author: "Редакция Среды",
    },
    codeSnippet: {
      filename: "mvp.config.ts",
      lines: [
        "export const mvp = {",
        '  hypothesis: "люди читают короткие разборы",',
        "  coreFlowOnly: true,",
        '  shipInDays: 3,',
        "};",
      ],
    },
  },
  {
    slug: "code-review-for-beginners",
    title: "Код-ревью для новичков: что смотреть первым",
    rubricSlug: "programming",
    rubricName: "Программирование",
    category: "СТАТЬЯ",
    date: "14 мая 2025",
    readTime: "6 мин чтения",
    excerpt:
      "Чек-лист для первых ревью: как читать чужой pull request, не придираться к скобкам и находить реальные риски.",
    lead: "Первое код-ревью часто вызывает ступор: кажется, что нужно знать весь проект наизусть. На самом деле достаточно двигаться сверху вниз — от смысла задачи к деталям.",
    visual: "review-diff",
    coverImage: "/media/covers/cover-code-review.jpg",
    coverAlt: "Код-ревью: разбор изменений на двух мониторах",
    heroBadge: "DIFF",
    sections: [
      {
        heading: "Начинайте с контекста, а не со строчек",
        paragraphs: [
          "Прежде чем искать опечатки, прочитайте описание PR и поймите, какую проблему он решает. Если изменения решают задачу слишком сложным способом, мелкие правки стиля не помогут.",
          "Проверьте граничные случаи: пустые списки, медленную сеть, отсутствие прав и отмену действия.",
        ],
      },
      {
        heading: "Тон комментариев важнее количества",
        paragraphs: [
          "Отделяйте обязательные замечания (баги, безопасность, поломка контракта) от советов по вкусу. Формулировка «здесь может упасть, если массив пустой» работает куда лучше, чем «написано плохо».",
        ],
      },
    ],
    quote: {
      text: "«Цель код-ревью — сделать код надёжнее, а команду сильнее, а не доказать правоту в комментариях».",
      author: "Инженерная памятка клуба",
    },
    codeSnippet: {
      filename: "review.diff",
      lines: [
        "- const title = items[0].title;",
        "+ const title = items[0]?.title ?? 'Без названия';",
        "  return renderCard({ title });",
      ],
    },
  },
  {
    slug: "first-junior-offer",
    title: "Первое техническое собеседование без паники",
    rubricSlug: "career",
    rubricName: "Карьера",
    category: "СТАТЬЯ",
    date: "10 мая 2025",
    readTime: "5 мин чтения",
    excerpt:
      "Как рассуждать вслух на лайвкодинге, что отвечать, если забыл синтаксис, и зачем задавать вопросы команде.",
    lead: "На собеседовании оценивают не только правильный ответ, но и то, как вы разбираете незнакомую задачу и реагируете на подсказки.",
    visual: "review-diff",
    coverImage: "/media/covers/cover-career.jpg",
    coverAlt: "Подготовка к первому техническому собеседованию",
    heroBadge: "CAREER",
    sections: [
      {
        heading: "Проговаривайте ход мысли",
        paragraphs: [
          "Тишина на три минуты пугает интервьюера больше, чем промежуточная гипотеза. Начните с простого решения в лоб, обозначьте его сложность и только потом оптимизируйте.",
        ],
      },
    ],
    quote: {
      text: "«Собеседование — это двусторонний разговор о том, удобно ли вам будет решать задачи вместе».",
      author: "Карьерный разбор Среды",
    },
    codeSnippet: {
      filename: "interview.md",
      lines: [
        "1. Уточнить ограничения и формат входа",
        "2. Озвучить базовое решение",
        "3. Проверить крайние случаи",
      ],
    },
  },
  {
    slug: "workstation-for-dev",
    title: "Рабочее окружение разработчика: минимум шума",
    rubricSlug: "hardware",
    rubricName: "Железо",
    category: "СТАТЬЯ",
    date: "6 мая 2025",
    readTime: "4 мин чтения",
    excerpt:
      "На что действительно влияет память, экран и терминал, а где можно не переплачивать на старте.",
    lead: "Удобная машина для кода начинается не с топового процессора, а с достаточного объёма оперативной памяти и спокойного экрана.",
    visual: "mvp-waves",
    coverImage: "/media/covers/cover-hardware.jpg",
    coverAlt: "Минималистичное рабочее место разработчика",
    heroBadge: "HW",
    sections: [
      {
        heading: "Баланс важнее пиковых цифр",
        paragraphs: [
          "Для локальных сборок, браузера и нескольких контейнеров критичнее 16–32 ГБ памяти и быстрый SSD, чем максимальная частота одного ядра.",
        ],
      },
    ],
    quote: {
      text: "«Лучший сетап — тот, о котором перестаёшь думать через пять минут после запуска редактора».",
      author: "Заметки по железу",
    },
    codeSnippet: {
      filename: "setup.txt",
      lines: [
        "RAM: 16-32 GB",
        "SSD: NVMe",
        "Display: matte IPS / HiDPI",
      ],
    },
  },
  {
    slug: "design-systems-in-media",
    title: "Зачем онлайн-медиа своя дизайн-система",
    rubricSlug: "media",
    rubricName: "Медиа",
    category: "ЛОНГРИД",
    date: "2 мая 2025",
    readTime: "6 мин чтения",
    excerpt:
      "Как токены, сетки и модульные карточки помогают выпускать материалы быстрее и держать узнаваемый характер.",
    lead: "Когда в редакции выходит несколько форматов в неделю, единая система шрифтов, отступов и акцентов экономит часы на каждой публикации.",
    visual: "git-graph",
    coverImage: "/media/covers/cover-media.jpg",
    coverAlt: "Компоненты дизайн-системы онлайн-медиа",
    heroBadge: "MEDIA",
    sections: [
      {
        heading: "Узнаваемость складывается из мелочей",
        paragraphs: [
          "Общий ритм заголовков, моноширинные подписи, аккуратные пиксельные акценты и предсказуемый контраст делают любую новую страницу частью одного целого.",
        ],
      },
    ],
    quote: {
      text: "«Дизайн-система освобождает время от рутины, чтобы тратить его на смысл материала».",
      author: "Дизайн-команда Среды",
    },
    codeSnippet: {
      filename: "tokens.css",
      lines: [
        "--font-display: 'Handjet', monospace;",
        "--font-sans: 'IBM Plex Sans', sans-serif;",
        "--font-mono: 'IBM Plex Mono', monospace;",
      ],
    },
  },
  {
    slug: "podcast-behind-the-scenes",
    title: "Как мы записываем технические подкасты без студии",
    rubricSlug: "podcasts",
    rubricName: "Подкасты",
    category: "ПОДКАСТ",
    date: "28 апреля 2025",
    readTime: "4 мин чтения",
    excerpt:
      "Простой сетап микрофонов, подготовка вопросов и монтаж, при котором разговор остаётся живым.",
    lead: "Хороший звук важнее дорогой камеры: слушатель простит простую обложку, но быстро закроет выпуск с эхом и перегрузом.",
    visual: "mvp-waves",
    coverImage: "/media/covers/cover-podcasts.jpg",
    coverAlt: "Студийный микрофон и наушники для записи подкаста",
    heroBadge: "AUDIO",
    sections: [
      {
        heading: "Сценарий без заученных реплик",
        paragraphs: [
          "Достаточно 5–6 опорных тем и честного интереса к опыту гостя — тогда выпуск звучит как живой разговор, а не зачитывание анкеты.",
        ],
      },
    ],
    quote: {
      text: "«Хороший подкаст — это разговор, в который слушателю хочется вставить реплику».",
      author: "Подкаст-редакция Среды",
    },
    codeSnippet: {
      filename: "record.sh",
      lines: [
        "# 48kHz / 24-bit WAV per track",
        "ffmpeg -i raw.wav -af loudnorm=I=-16 final.mp3",
      ],
    },
  },
];

export const teamMembers: TeamMemberCard[] = [
  {
    index: "01",
    name: "Карина",
    role: "Главная вредина",
    tag: "BOSS",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "02",
    name: "Полина",
    role: "Фронтендер",
    tag: "FRONT",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "03",
    name: "София",
    role: "Монтажер",
    tag: "EDIT",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "04",
    name: "Влад",
    role: "Клутой чел",
    tag: "COOL",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "05",
    name: "Илья",
    role: "СММ",
    tag: "SMM",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "06",
    name: "Лиза",
    role: "Генератор идей",
    tag: "IDEAS",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "07",
    name: "Давид",
    role: "Спикер",
    tag: "SPEAK",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "08",
    name: "Даниил",
    role: "Спикер",
    tag: "SPEAK",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "09",
    name: "Полина",
    role: "Видеограф",
    tag: "VIDEO",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "10",
    name: "Антон",
    role: "Монтажер",
    tag: "EDIT",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "11",
    name: "Алина",
    role: "СММ",
    tag: "SMM",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "12",
    name: "Саша",
    role: "Фронтендер",
    tag: "FRONT",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "13",
    name: "Костя",
    role: "Девопс",
    tag: "DEVOPS",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
  {
    index: "14",
    name: "Лиза",
    role: "Дизайнер",
    tag: "DESIGN",
    avatar: "/media/team/profile-placeholder.png",
    alt: "Нейтральная заглушка профиля участника команды",
  },
];

export const contacts: ContactItem[] = [
  {
    index: "01",
    name: "Telegram",
    handle: "@sreda_online_official",
    tag: "[OPEN]",
    href: "https://t.me/sreda_online_official",
    external: true,
  },
  {
    index: "02",
    name: "GitHub",
    handle: "github.com/Sreda-Media",
    tag: "[REPO]",
    href: "https://github.com/Sreda-Media",
    external: true,
  },
  {
    index: "03",
    name: "ВКонтакте",
    handle: "vk.ru/club243494176",
    tag: "[FEED]",
    href: "https://vk.ru/club243494176",
    external: true,
  },
  {
    index: "04",
    name: "Twitch",
    handle: "twitch.tv/sreda_online_official",
    tag: "[LIVE]",
    href: "https://www.twitch.tv/sreda_online_official",
    external: true,
  },
  {
    index: "05",
    name: "YouTube",
    handle: "@sreda_online_official3",
    tag: "[PLAY]",
    href: "https://youtube.com/@sreda_online_official3",
    external: true,
  },
  {
    index: "06",
    name: "Instagram",
    handle: "@sreda.online.official3",
    tag: "[SHOT]",
    href: "https://www.instagram.com/sreda.online.official3",
    external: true,
  },
  {
    index: "07",
    name: "TikTok",
    handle: "@sreda.online",
    tag: "[CLIP]",
    href: "https://www.tiktok.com/@sreda.online",
    external: true,
  },
  {
    index: "08",
    name: "media@sreda.example",
    handle: "mailto://editorial",
    tag: "[MAIL]",
    href: "mailto:media@sreda.example",
    external: false,
  },
];
