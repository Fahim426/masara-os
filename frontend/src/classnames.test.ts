/// <reference types="vite/client" />
import { expect, it } from "vitest";

// Tailwind 4 scans every source file and emits a utility for any class name it recognises,
// so a semantic name such as "row-2" silently gains `grid-row: 2`. Keep custom names clear of them.
const reserved =
  /^(block|inline|flex|grid|table|hidden|contents|fixed|absolute|relative|sticky|static|ring|outline|border|shadow|rounded|overline|underline|truncate|italic|uppercase|lowercase|capitalize|container|collapse|visible|invisible|filter|blur|grow|shrink|(row|col)-(\d+|auto|span-\d+)|(p|m|w|h|gap|z|order)-\d+)$/;

const sources = import.meta.glob<string>("./**/*.tsx", { query: "?raw", import: "default", eager: true });

it("uses no class names that collide with Tailwind utilities", () => {
  const hits: string[] = [];
  for (const [file, source] of Object.entries(sources)) {
    for (const m of source.matchAll(/className=(?:"([^"]+)"|\{"([^"]+)"|\{`([^`]+)`)/g))
      for (const name of (m[1] ?? m[2] ?? m[3]).split(/\s+/))
        if (reserved.test(name)) hits.push(file + ": " + name);
  }
  expect(hits).toEqual([]);
});
