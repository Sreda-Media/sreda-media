import type { Plugin } from "unified";

export function videoEmbed(source: string): string;
export function videoPlayer(source: string): {
  embed: string;
  vkHref: string | null;
};
declare const directives: Plugin;
export default directives;
