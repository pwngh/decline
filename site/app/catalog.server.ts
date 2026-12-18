// Everything on the catalog pages comes from calling the library itself while the site is built.
import { lookup, processors, type Matched } from "@pwngh/decline";
import type { IndexRow, SearchIndex } from "./search/search.ts";
import { processorCodeLists } from "../../api/catalog.mjs";
import catalog from "../../data/catalog.json";
import { PROVIDERS, type Category, type Provider } from "./content/catalog.ts";

export interface Row
  extends Pick<
    Matched,
    "code" | "reason" | "processorText" | "baseAction" | "cardStatus" | "processorDeclineType" | "sources"
  > {
  /** The same code calls for a different next step in another of this provider's fields. */
  varies: boolean;
}

export interface Section {
  api: string;
  field: string;
  /** `field-1` and so on, numbered down the provider's page. */
  anchor: string;
  rows: Row[];
}

interface CodeList {
  processor: string;
  profiles: { api: string; fields: Record<string, string[]> }[];
}

export const { dataVersion } = catalog;

/** Every published code, by processor, API and field. */
const codes = new Map<string, string[]>();
for (const { processor, profiles } of processorCodeLists(catalog) as Iterable<CodeList>) {
  for (const { api, fields } of profiles) {
    for (const [field, values] of Object.entries(fields)) {
      codes.set([processor, api, field].join("|"), values);
    }
  }
}

function entry(processor: string, api: string, field: string, code: string): Row {
  const result = lookup({ processor, api, field, code });
  // A page must never lose a row quietly, so anything but a match stops the build.
  if (!("sources" in result)) {
    throw new Error(`No entry for ${[processor, api, field, code].join(" / ")}`);
  }
  const { reason, processorText, baseAction, cardStatus, processorDeclineType, sources } = result;
  return { code, reason, processorText, baseAction, cardStatus, processorDeclineType, sources, varies: false };
}

/** Numeric codes first, in numeric order. The rest follow alphabetically. */
function byCode(a: string, b: string) {
  const [x, y] = [a, b].map((code) => (/^\d+$/.test(code) ? Number(code) : Infinity)) as [number, number];
  if (x !== y) return x - y;
  const [m, n] = [a.toLowerCase(), b.toLowerCase()];
  return m < n ? -1 : m > n ? 1 : a < b ? -1 : 1;
}

function readSections() {
  const profiles = processors();
  if ("error" in profiles) throw new Error(`The library could not read its catalog: ${profiles.error}`);

  const sections = new Map<string, Section[]>(PROVIDERS.map(({ id }) => [id, []]));
  for (const { processor, api, fields } of profiles) {
    const list = sections.get(processor);
    if (!list) throw new Error(`Add ${processor} to PROVIDER_GROUPS`);
    for (const [field, count] of Object.entries(fields)) {
      const rows = codes
        .get([processor, api, field].join("|"))!
        .toSorted(byCode)
        .map((code) => entry(processor, api, field, code));
      if (rows.length !== count) {
        throw new Error(`${processor} / ${api} / ${field} has ${rows.length} rows, not ${count}`);
      }
      list.push({ api, field, anchor: `field-${list.length + 1}`, rows });
    }
  }

  for (const list of sections.values()) {
    const sameCode = Map.groupBy(list.flatMap(({ rows }) => rows), ({ code }) => code);
    for (const rows of sameCode.values()) {
      const varies = new Set(rows.map(({ baseAction }) => baseAction)).size > 1;
      for (const row of rows) row.varies = varies;
    }
  }
  return sections;
}

const allSections = readSections();

/** Every published code. */
export const allRows = [...allSections.values()].flat().flatMap(({ rows }) => rows);

/** A provider's response fields, grouped by API. */
export function providerApis({ id }: Provider) {
  const groups = Map.groupBy(allSections.get(id)!, ({ api }) => api);
  return [...groups].map(([api, sections], i) => ({ api, anchor: `api-${i + 1}`, sections }));
}

/** Each provider with rows in this category, keeping only the matching rows of each field. */
export function categoryProviders({ field, value }: Category) {
  return PROVIDERS.flatMap((provider) => {
    const sections = allSections
      .get(provider.id)!
      .map((section) => ({ ...section, rows: section.rows.filter((row) => row[field] === value) }))
      .filter(({ rows }) => rows.length);
    const count = sections.reduce((sum, { rows }) => sum + rows.length, 0);
    return count ? [{ provider, sections, count }] : [];
  });
}

/** Every row the provider pages list, in the same order, with what the search dialog matches and filters on. */
export function searchIndex(): SearchIndex {
  const scopes: SearchIndex["scopes"] = {};
  const entriesByScope: SearchIndex["entriesByScope"] = {};
  for (const provider of PROVIDERS) {
    for (const { api, field, rows } of allSections.get(provider.id)!) {
      const scope = [provider.id, api, field].join("|");
      scopes[scope] = [provider.name, `providers/${provider.slug}/`];
      entriesByScope[scope] = rows.map(({ code }): IndexRow => {
        const { reason, processorText, baseAction, audience, errorKind, cardStatus } = lookup({
          processor: provider.id,
          api,
          field,
          code,
        }) as Matched;
        return [code, reason, processorText, baseAction, audience, errorKind, cardStatus];
      });
    }
  }
  return {
    dataVersion,
    scopes,
    entriesByScope,
    guides: [
      ["API Reference", "reference/", "SDK contract"],
      [
        "Public Calls & Parameters",
        "reference/#calls",
        "SDK signatures lookup inspect inspectBatch inspect_many detectAndInspect detect_and_inspect decide customerText customer_text processors provider operations",
      ],
      [
        "Output Fields, Enums & Error Shapes",
        "reference/#outputs",
        "response fields catalog entry reason baseAction action cardStatus errorKind audience processorDeclineType networkDeclineCategory",
      ],
      [
        "Install",
        "install/",
        "npm pip composer offline air-gapped command line cli npx mcp codex claude cursor docker compose curl http api server checkout verify release",
      ],
    ],
  };
}

/** The catalog as the browser loads it for comparisons and inspection: the library's own file, without spaces. */
export function catalogFile() {
  return JSON.stringify(catalog);
}
