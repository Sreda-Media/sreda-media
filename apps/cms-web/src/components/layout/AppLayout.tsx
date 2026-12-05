import { Home, PanelLeft, Users } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  NavLink,
  Navigate,
  Outlet,
  useLocation,
  useNavigate,
} from "react-router-dom";

import { DocumentStateBadge } from "@/components/layout/DocumentStateBadge";
import { LoadingState } from "@/components/layout/LoadingState";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { Button } from "@/components/ui/button";
import {
  demoCandidates,
  demoCurator,
  getInterviewByCandidateId as getInterviewByCandidateIdFromData,
  getReportByCandidateId,
} from "@/data/demoData";
import { AuthApiError, fetchCsrf, getMe, logout } from "@/lib/authApi";
import { describeAuthError } from "@/lib/authContract";
import { applyReportUpdate } from "@/lib/reportTransitions";
import { mockContentPlan } from "@/mocks/contentPlan";
import type { Me } from "@/types/auth";
import type {
  Candidate,
  CandidateReport,
  CuratorProfile,
  InterviewEntry,
} from "@/types/candidateReport";
import type { ContentPlanData } from "@/types/contentPlan";

export interface AppOutletContext {
  me: Me;
  contentPlan: ContentPlanData;
  candidates: Candidate[];
  curator: CuratorProfile;
  reports: Record<string, CandidateReport>;
  getCandidateById: (id: string) => Candidate | undefined;
  getReportById: (candidateId: string) => CandidateReport | undefined;
  getInterviewByCandidateId: (candidateId: string) => InterviewEntry[];
  updateReport: (report: CandidateReport) => void;
}

const NAV_ITEMS = [
  { to: "/", label: "Главная (Ментор)", icon: Home, end: true },
  { to: "/candidates", label: "Кандидаты", icon: Users, end: false },
] as const;

const REPORT_ROUTE_PATTERN = /^\/candidates\/([^/]+)\/(?:report|review)\/?$/;

/**
 * Ширина рабочей области зависит от типа страницы (docs/design-system.md §3.2):
 * списки и дашборд — `max-w-6xl`, текстовые страницы — `max-w-4xl`
 * для комфортной длины строки 65–75 символов.
 */
function getContentWidthClass(pathname: string): string {
  if (
    pathname === "/" ||
    pathname === "/candidates" ||
    pathname === "/candidates/"
  ) {
    return "max-w-6xl";
  }
  return "max-w-4xl";
}

function getReportCandidateId(pathname: string): string | undefined {
  return REPORT_ROUTE_PATTERN.exec(pathname)?.[1];
}

function AppShell({ me }: { me: Me }) {
  const [candidates, setCandidates] = useState<Candidate[]>(demoCandidates);
  const [curator, setCurator] = useState<CuratorProfile>(demoCurator);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const [reports, setReports] = useState<Record<string, CandidateReport>>(
    () => {
      // `getReportByCandidateId` возвращает глубокую копию, поэтому словарь
      // не делит состояние с демонстрационными данными модуля.
      const initial: Record<string, CandidateReport> = {};
      for (const candidate of demoCandidates) {
        const report = getReportByCandidateId(candidate.id);
        if (report) {
          initial[candidate.id] = report;
        }
      }
      return initial;
    },
  );

  // Зеркала изменяемого состояния, синхронизируемые синхронно внутри
  // `updateReport`. Синхронизация через `useEffect` не подходит: два вызова
  // `updateReport` в одном тике прочитали бы устаревшее предыдущее состояние
  // и потеряли бы событие в ленте или переход `pipelineStage` (§11.2).
  const reportsRef = useRef(reports);
  const candidatesRef = useRef(candidates);
  const curatorRef = useRef(curator);

  const activeReportCandidateId = getReportCandidateId(location.pathname);
  const activeReport = activeReportCandidateId
    ? reports[activeReportCandidateId]
    : undefined;
  const headerDocumentState = activeReport?.documentState;

  const updateReport = useCallback((updatedReport: CandidateReport) => {
    const previous = {
      reports: reportsRef.current,
      candidates: candidatesRef.current,
      curator: curatorRef.current,
    };

    const next = applyReportUpdate(previous, updatedReport);

    // Синхронно обновляем зеркала до `setState`: следующий вызов
    // `updateReport` в том же тике увидит актуальное предыдущее состояние.
    reportsRef.current = next.reports;
    candidatesRef.current = next.candidates;
    curatorRef.current = next.curator;

    setReports(next.reports);
    // `applyReportUpdate` возвращает те же ссылки, если переход этапа
    // не требуется, — лишние ре-рендеры не нужны.
    if (next.candidates !== previous.candidates) {
      setCandidates(next.candidates);
    }
    if (next.curator !== previous.curator) {
      setCurator(next.curator);
    }
  }, []);

  const getReportById = useCallback(
    (candidateId: string) => reports[candidateId],
    [reports],
  );

  // Кандидат читается из изменяемого состояния, а не из демоданных:
  // после утверждения отчёта `pipelineStage` обновляется в `candidates`,
  // и профиль должен показывать актуальный этап.
  const getCandidateById = useCallback(
    (id: string) => candidates.find((candidate) => candidate.id === id),
    [candidates],
  );

  // Материалы интервью отдаются копией массива: страницы не должны
  // мутировать демонстрационные данные модуля.
  //
  // ВНИМАНИЕ (тех. долг, docs/decisions.md §11.7): результат НЕ мемоизирован,
  // каждый вызов возвращает новый массив. Не использовать результат этого
  // геттера в зависимостях `useMemo` / `useEffect` / `useCallback` — иначе
  // эффект будет перезапускаться на каждом рендере.
  const getInterviewByCandidateId = useCallback(
    (candidateId: string) => [
      ...getInterviewByCandidateIdFromData(candidateId),
    ],
    [],
  );

  // Явный выход очищает сессию на сервере и уводит на страницу входа.
  // In-memory состояние каркаса при этом размонтируется штатно; это не отказ
  // сохранения, который по AC-2 не должен сбрасывать состояние карточки.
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

  const contextValue = useMemo<AppOutletContext>(
    () => ({
      me,
      contentPlan: mockContentPlan,
      candidates,
      curator,
      reports,
      getCandidateById,
      getReportById,
      getInterviewByCandidateId,
      updateReport,
    }),
    [
      me,
      candidates,
      curator,
      reports,
      getCandidateById,
      getReportById,
      getInterviewByCandidateId,
      updateReport,
    ],
  );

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
              Наставник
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
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              aria-label={item.label}
              title={item.label}
              className={({ isActive }) =>
                `flex items-center rounded-xl text-sm transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E5BA41] focus-visible:ring-offset-1 ${
                  isSidebarCollapsed
                    ? "justify-center px-0 py-2.5"
                    : "gap-2.5 px-3 py-2"
                } ${
                  isActive
                    ? "bg-[#F2CA52] font-medium text-[#1E2028] shadow-xs"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                }`
              }
            >
              <item.icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              {!isSidebarCollapsed && (
                <span className="truncate">{item.label}</span>
              )}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-border bg-background">
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5 sm:px-8">
            <div>
              <p className="text-base font-semibold text-foreground">
                Цифровой двойник наставника
              </p>
              <p className="text-sm text-muted-foreground">
                Интерактивный прототип · Вымышленные данные
              </p>
            </div>
            <div className="flex items-center gap-2">
              {headerDocumentState && (
                <DocumentStateBadge state={headerDocumentState} />
              )}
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
          <div
            className={`mx-auto w-full ${getContentWidthClass(location.pathname)}`}
          >
            <div className="cms-workspace">
              <Outlet context={contextValue} />
            </div>
          </div>
        </main>

        <footer className="border-t border-border bg-background">
          <div
            className={`mx-auto w-full space-y-1 px-4 py-5 sm:px-8 text-sm text-muted-foreground ${getContentWidthClass(location.pathname)}`}
          >
            <p>
              Прототип на вымышленных данных. Интеграция с 1С и генерация ИИ не
              подключены.
            </p>
            <p>
              Изменения сохраняются между страницами, но сбрасываются при
              перезагрузке.
            </p>
          </div>
        </footer>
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
