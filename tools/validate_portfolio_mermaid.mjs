import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

const tooling = process.argv[2];
if (!tooling) throw new Error("Pass the isolated Mermaid tooling directory");
const requireTool = createRequire(path.resolve(tooling, "package.json"));
const { JSDOM } = requireTool("jsdom");
const dom = new JSDOM("<!doctype html><html><body></body></html>", { pretendToBeVisual: true });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
const { default: mermaid } = await import(pathToFileURL(requireTool.resolve("mermaid")).href);
mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
const source = fs.readFileSync("docs/portfolio/visual-overview.md", "utf8");
const diagrams = [...source.matchAll(/```mermaid\s*\n([\s\S]*?)```/g)];
if (!diagrams.length) throw new Error("No Mermaid diagrams found");
for (let i = 0; i < diagrams.length; i++) {
  const result = await mermaid.parse(diagrams[i][1]);
  console.log("Diagram", i + 1, result.diagramType);
}
