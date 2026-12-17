import { index, layout, route, type RouteConfig } from "@react-router/dev/routes";

export default [
  index("routes/home.tsx"),
  route("inspect", "routes/inspect.ts"),
  route("search-index.json", "routes/search-index.ts"),
  route("catalog.json", "routes/catalog-file.ts"),
  layout("routes/layout.tsx", [
    route("docs/", "routes/docs.tsx"),
    route("reference/", "routes/reference.tsx"),
    route("providers/:slug/", "routes/provider.tsx"),
    route("categories/:slug/", "routes/category.tsx"),
    route("compare/", "routes/compare.tsx"),
  ]),
] satisfies RouteConfig;
