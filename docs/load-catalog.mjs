// Both tools use this static catalog. Lookup inputs never enter the request.
const dataUrl = new URL("./inspect/data.json", import.meta.url);
let catalogData;

export function loadCatalog() {
  catalogData ??= fetch(dataUrl).then(response => {
    if (!response.ok) throw new Error("Could not load the catalog.");
    return response.json();
  }).catch(error => {
    catalogData = undefined;
    throw error;
  });
  return catalogData;
}
