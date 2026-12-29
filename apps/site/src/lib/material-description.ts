import type { CollectionEntry } from "astro:content";
import remarkDirective from "remark-directive";
import remarkParse from "remark-parse";
import { unified } from "unified";

const markdown = unified().use(remarkParse).use(remarkDirective);
type Inline = Extract<
  ReturnType<typeof markdown.parse>["children"][number],
  { type: "paragraph" }
>["children"][number];

function inlineText(node: Inline): string {
  switch (node.type) {
    case "text":
    case "inlineCode":
      return node.value;
    case "break":
      return " ";
    case "emphasis":
    case "strong":
    case "link":
    case "linkReference":
      return node.children.map(inlineText).join("");
    default:
      return "";
  }
}

export function materialDescription(
  entry: CollectionEntry<"articles">,
): string {
  if (entry.data.kind === "video") return entry.data.payload.description;

  for (const node of markdown.parse(entry.body ?? "").children) {
    if (node.type !== "paragraph") continue;
    const text = node.children
      .map(inlineText)
      .join("")
      .replace(/\s+/gu, " ")
      .trim();
    const chars = Array.from(text);
    if (chars.length > 200) return chars.slice(0, 199).join("").trimEnd() + "…";
    if (text) return text;
  }

  return entry.data.title;
}
