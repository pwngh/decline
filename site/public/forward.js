// An old address of a page sends the visitor to the page's new address, with the query and the fragment it had.
// A section that moved to another page is listed with that page, and its fragment leads there.
const { to, anchors } = document.currentScript.dataset;
// A stub cached from before the map existed has none.
const moved = JSON.parse(anchors ?? "{}");
const fragment = location.hash.slice(1);
const page = new URL(Object.hasOwn(moved, fragment) ? moved[fragment] : to, location.href);
location.replace(page.pathname + location.search + location.hash);
