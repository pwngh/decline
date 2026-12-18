import type { Route } from "../routes/+types/install";

/** Everything the install page's loader prepares: the commands, one result and the versions they name. */
export type InstallProps = Route.ComponentProps["loaderData"];
