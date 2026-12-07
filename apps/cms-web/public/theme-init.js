// Инициализация темы ДО React: inline-скрипт запрещён CSP `script-src 'self'`,
// поэтому код вынесен в отдельный файл и подключается как внешний ресурс.
(function () {
  try {
    var stored = window.localStorage.getItem("mentor-theme");
    var isDark =
      stored === "dark" ||
      (stored !== "light" &&
        window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", isDark);
  } catch {
    // localStorage может быть недоступен — остаёмся в светлой теме.
  }
})();
