import { describe, expect, it } from "vitest";

import { mockContentPlan } from "@/mocks/contentPlan";
import type { MaterialStatus } from "@/types/contentPlan";

describe("content plan mock data", () => {
  it("references existing rubrics, assignees and coauthors", () => {
    const { materials, rubrics, authors } = mockContentPlan;
    const rubricIds = rubrics.map(({ id }) => id);
    const authorIds = authors.map(({ id }) => id);

    for (const material of materials) {
      expect(rubricIds, material.id).toContain(material.rubricId);
      expect(authorIds, material.id).toContain(material.assigneeId);
      for (const coauthorId of material.coauthorIds) {
        expect(authorIds, material.id).toContain(coauthorId);
      }
    }
  });

  it("covers all eight material statuses", () => {
    const expectedStatuses = {
      idea: true,
      in_progress: true,
      in_review: true,
      changes_requested: true,
      approved: true,
      scheduled: true,
      published: true,
      cancelled: true,
    } satisfies Record<MaterialStatus, true>;

    expect(
      new Set(mockContentPlan.materials.map(({ status }) => status)),
    ).toEqual(new Set(Object.keys(expectedStatuses)));
  });
});
