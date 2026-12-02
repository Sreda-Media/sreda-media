import type { ContentPlanMaterial } from "@/types/contentPlan";

export interface ContentPlanFilters {
  status?: ContentPlanMaterial["status"];
  rubricId?: ContentPlanMaterial["rubricId"];
  kind?: ContentPlanMaterial["kind"];
  assigneeId?: ContentPlanMaterial["assigneeId"];
  overdueOnly?: boolean;
  query?: string;
}

export function isMaterialOverdue(
  material: Pick<ContentPlanMaterial, "status" | "plannedDate">,
  today: string,
): boolean {
  // Both values are calendar dates in YYYY-MM-DD format.
  return (
    material.plannedDate < today &&
    material.status !== "published" &&
    material.status !== "cancelled"
  );
}

export function filterContentPlanMaterials(
  materials: readonly ContentPlanMaterial[],
  filters: ContentPlanFilters,
  today: string,
): ContentPlanMaterial[] {
  const query = filters.query?.trim().toLowerCase();

  return materials.filter(
    (material) =>
      (!filters.status || material.status === filters.status) &&
      (!filters.rubricId || material.rubricId === filters.rubricId) &&
      (!filters.kind || material.kind === filters.kind) &&
      (!filters.assigneeId || material.assigneeId === filters.assigneeId) &&
      (!filters.overdueOnly || isMaterialOverdue(material, today)) &&
      (!query || material.title.toLowerCase().includes(query)),
  );
}
