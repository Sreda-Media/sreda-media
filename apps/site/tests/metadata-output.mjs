import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { parse } from "parse5";
import { SaxesParser } from "saxes";

export async function readFeed(dist, pathname) {
  const contents = await readFile(join(dist, pathname), "utf8");
  const document = { children: [] };
  const stack = [document];
  const parser = new SaxesParser();

  parser.on("opentag", ({ name, attributes }) => {
    const node = { name, attributes, children: [], text: "" };
    stack.at(-1).children.push(node);
    stack.push(node);
  });
  parser.on("closetag", () => stack.pop());
  for (const event of ["text", "cdata"]) {
    parser.on(event, (value) => {
      if (stack.length > 1) stack.at(-1).text += value;
    });
  }
  parser.write(contents).close();

  const rss = child(document, "rss");
  assert.equal(rss.attributes.version, "2.0", pathname);
  const channel = child(rss, "channel");
  return {
    title: childText(channel, "title"),
    link: childText(channel, "link"),
    description: childText(channel, "description"),
    language: childText(channel, "language"),
    items: channel.children
      .filter(({ name }) => name === "item")
      .map((item) => {
        const { attributes, text } = child(item, "guid");
        assert.equal(attributes.isPermaLink, "false", pathname);
        assert.ok(text.trim(), pathname);
        return {
          guid: text,
          title: childText(item, "title"),
          link: childText(item, "link"),
          pubDate: childText(item, "pubDate"),
          description: childText(item, "description"),
          category: childText(item, "category"),
        };
      }),
  };
}

function child(parent, name) {
  const matches = parent.children.filter((node) => node.name === name);
  assert.equal(matches.length, 1, `Expected one <${name}> in RSS`);
  return matches[0];
}

function childText(parent, name) {
  const node = child(parent, name);
  assert.equal(node.children.length, 0, `Expected text in <${name}>`);
  assert.ok(node.text.trim(), `Empty <${name}>`);
  return node.text;
}

export async function readPage(dist, pathname) {
  const file = pathname.endsWith(".html")
    ? pathname
    : join(pathname, "index.html");
  const document = parse(await readFile(join(dist, file), "utf8"));
  const html = document.childNodes.find(({ tagName }) => tagName === "html");
  const head = html.childNodes.find(({ tagName }) => tagName === "head");
  const tags = head.childNodes
    .filter(({ tagName }) => tagName)
    .map((tag) => ({
      tagName: tag.tagName,
      text: textContent(tag),
      attrs: Object.fromEntries(
        tag.attrs.map(({ name, value }) => [name, value]),
      ),
    }));
  const body = html.childNodes.find(({ tagName }) => tagName === "body");
  const links = [...elements(body, "a")].map((tag) => ({
    text: textContent(tag).trim(),
    href: tag.attrs.find(({ name }) => name === "href")?.value,
  }));
  const headings = [...elements(body, "h1")].map((tag) =>
    textContent(tag).trim(),
  );
  return { tags, headings, links };
}

function* elements(node, name) {
  if (node.tagName === name) yield node;
  for (const child of node.childNodes ?? []) yield* elements(child, name);
}

function textContent(node) {
  return node.value ?? (node.childNodes ?? []).map(textContent).join("");
}

export function oneValue(tags, matches, attribute, label) {
  const found = tags.filter(matches);
  assert.equal(found.length, 1, `Expected one ${label}`);
  const value = attribute ? found[0].attrs[attribute] : found[0].text;
  assert.ok(value?.trim(), `Empty ${label}`);
  return value;
}

export function ogValue(tags, property) {
  const qualified = `og:${property}`;
  return oneValue(
    tags,
    ({ tagName, attrs }) => tagName === "meta" && attrs.property === qualified,
    "content",
    qualified,
  );
}
