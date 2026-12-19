import { createBrowserRouter } from "react-router-dom";

import { AppLayout } from "@/components/layout/AppLayout";
import { LoadingState } from "@/components/layout/LoadingState";
import { HomePage } from "@/pages/HomePage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";

export function createRouter() {
  return createBrowserRouter(
    [
      { path: "login", element: <LoginPage /> },
      {
        path: "/",
        element: <AppLayout />,
        hydrateFallbackElement: <LoadingState label="Загружаем редакцию…" />,
        children: [
          { index: true, element: <HomePage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
    { basename: import.meta.env.BASE_URL },
  );
}
