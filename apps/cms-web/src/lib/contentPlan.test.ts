import { describe, expect, it } from "vitest";

import {
  filterContentPlanMaterials,
  isMaterialOverdue,
} from "@/lib/contentPlan";
import { mockContentPlan } from "@/mocks/contentPlan";

const { materials } = mockContentPlan;
const today = "2026-11-29";

describe("isMaterialOverdue", () => {
  it.each([
    { plannedDate: "2026-11-28", status: "in_progress", overdue: true },
    { plannedDate: "2026-11-29", status: "in_progress", overdue: false },
    { plannedDate: "2026-11-30", status: "in_progress", overdue: false },
    { plannedDate: "2026-11-28", status: "published", overdue: false },
    { plannedDate: "2026-11-28", status: "cancelled", overdue: false },
  ] as const)(
    "returns $overdue for $status due on $plannedDate",
    ({ plannedDate, status, overdue }) => {
      expect(isMaterialOverdue({ plannedDate, status }, today)).toBe(overdue);
    },
  );
});

describe("filterContentPlanMaterials", () => {
  it("finds only the two overdue mock materials on 29 November", () => {
    const result = filterContentPlanMaterials(
      materials,
      { overdueOnly: true },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual([
      "retro-computing",
      "workshop-tour",
    ]);
  });

  it("filters by status", () => {
    const result = filterContentPlanMaterials(
      materials,
      { status: "approved" },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual(["volunteer-team"]);
  });

  it("filters by rubric", () => {
    const result = filterContentPlanMaterials(
      materials,
      { rubricId: "technology" },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual([
      "retro-computing",
      "digital-archive",
    ]);
  });

  it("filters by material kind", () => {
    const result = filterContentPlanMaterials(
      materials,
      { kind: "video" },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual([
      "retro-computing",
      "workshop-tour",
    ]);
  });

  it("combines the filters", () => {
    const result = filterContentPlanMaterials(
      materials,
      {
        kind: "video",
        rubricId: "campus",
        status: "changes_requested",
        overdueOnly: true,
      },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual(["workshop-tour"]);
  });

  it("returns an empty list when no material matches all filters", () => {
    const result = filterContentPlanMaterials(
      materials,
      { status: "published", overdueOnly: true },
      today,
    );
    expect(result).toEqual([]);
  });

  it("filters by assignee", () => {
    const result = filterContentPlanMaterials(
      materials,
      { assigneeId: "alina" },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual([
      "retro-computing",
      "workshop-tour",
      "november-digest",
    ]);
  });

  it("ignores whitespace and case in the title search", () => {
    const result = filterContentPlanMaterials(
      materials,
      { query: "  ЦИФРОВОЙ АРХИВ " },
      today,
    );
    expect(result.map(({ id }) => id)).toEqual(["digital-archive"]);
  });

  it("keeps the original sequence when filters are empty", () => {
    expect(
      filterContentPlanMaterials(materials, { query: "  " }, today),
    ).toEqual(materials);
  });
});
