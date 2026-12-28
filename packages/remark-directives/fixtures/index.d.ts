export interface HtmlFixture {
  readonly id: string;
  readonly expect: "html";
  readonly markdown: string;
  readonly htmlIncludes: readonly string[];
  readonly htmlExcludes?: readonly string[];
}

export interface ErrorFixture {
  readonly id: string;
  readonly expect: "error";
  readonly markdown: string;
  readonly errorIncludes: string;
  readonly errorFragment?: string;
  readonly errorLine?: number;
}

export type MarkdownFixture = HtmlFixture | ErrorFixture;

export const markdownFixtures: readonly MarkdownFixture[];
export const positiveFixtures: readonly HtmlFixture[];
export const negativeFixtures: readonly ErrorFixture[];
export default markdownFixtures;
