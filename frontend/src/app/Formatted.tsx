// Fills a message's {name} placeholders with elements, such as links, keeping the
// message's own word order (which differs between languages). The parts are one Fragment's
// fixed children, not an array: an array needs a keyed Fragment around each part, and in a
// long list those outweigh the text in the data sent with the page.
import { createElement, Fragment, type ReactNode } from "react";

export function Formatted({ message, values }: { message: string; values: Record<string, ReactNode> }) {
  const parts = message.split(/\{(\w+)\}/g).map((part, i) => (i % 2 === 1 && part in values ? values[part] : part));
  return createElement(Fragment, null, ...parts);
}
