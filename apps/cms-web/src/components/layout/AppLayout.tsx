import { LayoutList, PanelLeft } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { NavLink, Navigate, Outlet, useNavigate } from "react-router-dom";

import { LoadingState } from "@/components/layout/LoadingState";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Button } from "@/components/ui/button";
import { AuthApiError, fetchCsrf, getMe, logout } from "@/lib/authApi";
import { describeAuthError } from "@/lib/authContract";
import { mockContentPlan } from "@/mocks/contentPlan";
import type { Me } from "@/types/auth";
import type { ContentPlanData } from "@/types/contentPlan";

export interface AppOutletContext {
  contentPlan: ContentPlanData;
}

const outletContext = {
  contentPlan: mockContentPlan,
} satisfies AppOutletContext;

function AppShell({ me }: { me: Me }) {
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const navigate = useNavigate();

  const [logoutError, setLogoutError] = useState<string | null>(null);
  const handleLogout = useCallback(async () => {
    setLogoutError(null);
    try {
      // Logout — первый POST в этой вкладке: освежаем CSRF-cookie до него (§5, Q5).
      await fetchCsrf();
      await logout();
      navigate("/login", { replace: true });
    } catch (error) {
      if (error instanceof AuthApiError && error.status === 401) {
        navigate("/login", { replace: true });
        return;
      }
      // Сетевая/временная ошибка: сессия могла сохраниться, не уводим на вход.
      setLogoutError(describeAuthError(error));
    }
  }, [navigate]);

  return (
    <div className="cms-shell flex min-h-screen bg-background text-foreground">
      <aside
        id="app-sidebar"
        className={`flex shrink-0 flex-col overflow-hidden border-r border-border bg-sidebar transition-[width] duration-200 ease-out motion-reduce:transition-none ${
          isSidebarCollapsed ? "w-16" : "w-60"
        }`}
      >
        <div
          className={`hidden h-16 shrink-0 items-center md:flex ${
            isSidebarCollapsed ? "justify-center px-2" : "justify-between px-4"
          }`}
        >
          {!isSidebarCollapsed && (
            <span className="truncate text-sm font-semibold text-foreground">
              Sreda Media
            </span>
          )}
          <button
            type="button"
            onClick={() => setIsSidebarCollapsed((prev) => !prev)}
            aria-expanded={!isSidebarCollapsed}
            aria-controls="app-sidebar"
            aria-label={
              isSidebarCollapsed
                ? "Развернуть боковое меню"
                : "Свернуть боковое меню"
            }
            title={
              isSidebarCollapsed
                ? "Развернуть боковое меню"
                : "Свернуть боковое меню"
            }
            className="rounded-lg p-2 text-muted-foreground transition-colors duration-150 hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E5BA41] focus-visible:ring-offset-1 focus-visible:ring-offset-background"
          >
            <PanelLeft className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <nav
          aria-label="Боковая навигация"
          className="flex flex-1 flex-col gap-1 px-2 py-2"
        >
          <NavLink
            to="/"
            end
            aria-label="Контент-план"
            title="Контент-план"
            className={({ isActive }) =>
              `flex items-center rounded-xl text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E5BA41] focus-visible:ring-offset-1 focus-visible:ring-offset-background ${
                isSidebarCollapsed
                  ? "justify-center px-0 py-2.5"
                  : "gap-2.5 px-3 py-2"
              } ${
                isActive
                  ? "bg-[#F2CA52] font-medium text-[#1E2028]"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              }`
            }
          >
            <LayoutList className="h-4 w-4 shrink-0" aria-hidden="true" />
            {!isSidebarCollapsed && (
              <span className="truncate">Контент-план</span>
            )}
          </NavLink>
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-border bg-background">
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5 sm:px-8">
            <div>
              <p className="text-base font-semibold text-foreground">
                Редакция Sreda Media
              </p>
              <p className="text-sm text-muted-foreground">
                Прототип на тестовых данных
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span className="hidden text-sm text-muted-foreground sm:inline">
                {me.name}
              </span>
              <ThemeToggle />
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => void handleLogout()}
              >
                Выйти
              </Button>
              {logoutError && (
                <p className="text-sm text-destructive" role="alert">
                  {logoutError}
                </p>
              )}
            </div>
          </div>
        </header>

        <main className="cms-main flex-1 px-4 py-8 sm:px-8 lg:py-10">
          <div className="cms-workspace mx-auto w-full max-w-6xl">
            <Outlet context={outletContext} />
          </div>
        </main>
      </div>
    </div>
  );
}

type AuthState =
  | { readonly status: "checking" }
  | { readonly status: "ready"; readonly me: Me }
  | { readonly status: "unauthenticated" }
  | { readonly status: "denied" }
  | { readonly status: "unavailable"; readonly message: string };

/**
 * Подтверждает сессию перед показом редакционного интерфейса.
 */
export function AppLayout() {
  const [auth, setAuth] = useState<AuthState>({ status: "checking" });

  useEffect(() => {
    if (auth.status !== "checking") {
      return;
    }
    let active = true;
    getMe().then(
      (me) => {
        if (active) {
          setAuth({ status: "ready", me });
        }
      },
      (error: unknown) => {
        if (!active) {
          return;
        }
        if (error instanceof AuthApiError && error.status === 401) {
          setAuth({ status: "unauthenticated" });
        } else if (error instanceof AuthApiError && error.status === 403) {
          setAuth({ status: "denied" });
        } else {
          // Сетевая ошибка/503: сессия могла сохраниться, не уводим на логин.
          setAuth({ status: "unavailable", message: describeAuthError(error) });
        }
      },
    );
    return () => {
      active = false;
    };
  }, [auth.status]);

  if (auth.status === "checking") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <LoadingState label="Проверяем вход…" />
      </div>
    );
  }

  if (auth.status === "unauthenticated") {
    return <Navigate to="/login" replace />;
  }

  if (auth.status === "unavailable" || auth.status === "denied") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="space-y-4 text-center">
          <p role="alert">
            {auth.status === "denied" ? "Доступ к CMS запрещён" : auth.message}
          </p>
          <Button type="button" onClick={() => setAuth({ status: "checking" })}>
            Повторить
          </Button>
        </div>
      </div>
    );
  }

  return <AppShell me={auth.me} />;
}
