// The commands the pages show, read from the Markdown guides that publish them. Each reader stops the build when
// its heading or block is gone, so a page never shows a command its guide has dropped.
import readme from "../../README.md?raw";

/** The text under one heading of a Markdown file, up to the next heading of level 2 or 3. */
export function section(markdown: string, heading: string) {
  const found = markdown.split(/^#{2,3} /m).find((part) => part.startsWith(`${heading}\n`));
  if (!found) throw new Error(`There is no "${heading}" section to read a sample from.`);
  return found.slice(heading.length).trim();
}

function blocks(markdown: string) {
  return [...markdown.matchAll(/^```\w*\n(.*?)\n```$/gms)].map((block) => block[1]!);
}

/** A code block under one heading of a Markdown file. */
export function codeIn(markdown: string, heading: string, index = 0) {
  const block = blocks(section(markdown, heading))[index];
  if (block === undefined) throw new Error(`The "${heading}" section has no code block ${index + 1}.`);
  return block;
}

/** A code block under a heading that repeats in the file, read inside the level 2 section that holds it. */
export function codeUnder(markdown: string, parent: string, heading: string, index = 0) {
  const part = markdown.split(/^## /m).find((text) => text.startsWith(`${parent}\n`));
  if (!part) throw new Error(`There is no "${parent}" section to read a sample from.`);
  return codeIn(part, heading, index);
}

/** The code block of a Markdown file that holds exactly one. */
export function onlyCode(markdown: string, name: string) {
  const found = blocks(markdown);
  if (found.length !== 1) throw new Error(`${name} should hold exactly one code block.`);
  return found[0]!;
}

/** The README's install command for one client. */
export function installCommand(client: string) {
  const row = readme.split("\n").find((line) => line.startsWith(`| ${client} |`));
  const command = row && /`([^`]+)`/.exec(row)?.[1];
  if (!command) throw new Error(`The README has no install command for ${client}.`);
  return command;
}

/** The command the README gives for starting the MCP server. */
export function mcpLaunch() {
  const found = blocks(section(readme, "MCP"));
  if (found.length !== 1) throw new Error("The README's MCP section should hold exactly one code block.");
  return found[0]!;
}

/** The version of the published packages, as the README's MCP command pins it. */
export function publishedVersion() {
  const version = /@pwngh\/decline@(\S+)/.exec(mcpLaunch())?.[1];
  if (!version) throw new Error("The README's MCP command should pin a version.");
  return version;
}
