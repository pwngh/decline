// An old address of a page sends the visitor to the page's new address, with the query and the fragment it had.
const page = new URL(document.currentScript.dataset.to, location.href);
location.replace(page.pathname + location.search + location.hash);
