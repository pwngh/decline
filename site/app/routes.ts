import { layout, route, type RouteConfig } from "@react-router/dev/routes";

export default [
  layout("routes/layout.tsx", [
    route("docs/", "routes/docs.tsx"),
    route("reference/", "routes/reference.tsx"),
    route("providers/:slug/", "routes/provider.tsx"),
    route("categories/:slug/", "routes/category.tsx"),
  ]),
] satisfies RouteConfig;
