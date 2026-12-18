import type { Route } from "../routes/+types/docs";

/** Everything the docs page's loader prepares: highlighted samples, their results and the previews. */
export type DocsProps = Route.ComponentProps["loaderData"];
