import { useOutletContext } from "react-router-dom";

import type { AppOutletContext } from "@/components/layout/AppLayout";
import { EmptyState } from "@/components/layout/EmptyState";

export function HomePage() {
  const {
    contentPlan: { materials },
  } = useOutletContext<AppOutletContext>();

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Контент-план</h1>
      {materials.length === 0 ? (
        <EmptyState
          title="В контент-плане пока нет материалов"
          description="Здесь будут материалы редакции."
        />
      ) : (
        <ul className="divide-y divide-border">
          {materials.map((material) => (
            <li
              key={material.id}
              className="flex flex-col gap-1 py-3 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4"
            >
              <span className="min-w-0 break-words font-medium">
                {material.title}
              </span>
              <time
                className="shrink-0 text-sm text-muted-foreground"
                dateTime={material.plannedDate}
              >
                {material.plannedDate.split("-").reverse().join(".")}
              </time>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
