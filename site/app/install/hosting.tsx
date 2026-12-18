import { Code } from "../components/code.tsx";
import type { InstallProps } from "./props.ts";

/** Running the API in Docker and keeping old catalog versions available. */
export function Hosting({ code }: InstallProps) {
  return (
    <>
      <section id="container">
        <h3>Run the API in Docker</h3>
        <p>From the repository root, build the image and publish port 3000 on loopback.</p>
        <Code {...code.docker} />
        <p>
          <code>GET /healthz</code> returns the catalog version. <code>GET /openapi.json</code> describes
          the routes. Send a lookup’s <code>ETag</code> in <code>If-None-Match</code> to revalidate it.
        </p>
      </section>
      <section id="http-pins">
        <h3>Keep a versioned API URL working</h3>
        <p>
          On a self-hosted Docker deployment, <code>/v1/</code> uses the live image.{" "}
          <code>{"/v1@{dataVersion}/"}</code> serves the routes, status codes and response bodies from the
          image you registered for that version. From a source checkout with Python 3.9+ and Docker Compose
          v2 or later, run:
        </p>
        <Code {...code.pins} />
        <Code {...code.pinnedLookup} />
        <p>
          To upgrade, rebuild the image and regenerate the Compose file with the new image ID. Run{" "}
          <code>add</code> for each new version you want to retain. The first registration owns that version
          even if a later build contains identical catalog data.
        </p>
        <p>
          Compose runs one service and creates one network per distinct retained or live image. Back up the
          pin directory and retained images with <code>docker image save</code> and restore images with{" "}
          <code>docker image load</code>.
        </p>
        <p>
          An unregistered version returns <code>404</code>. An unavailable registered service returns a gateway
          error.
        </p>
      </section>
    </>
  );
}
