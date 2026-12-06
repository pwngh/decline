/** Iterate stored rows without expanding ranges. */
export function* storedEntries(catalog) {
  for (const {exact, ranges} of Object.values(catalog.entriesByScope)) {
    yield* Object.values(exact);
    yield* ranges;
  }
}

/** Return a caller-owned copy of one stored row and its citations. */
export function hydrateEntry(catalog, {sourceIds, ...entry}) {
  return structuredClone({...entry, sources: sourceIds.map((id) => catalog.sources[id])});
}
