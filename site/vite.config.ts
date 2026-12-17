import { reactRouter } from "@react-router/dev/vite";
import { defineConfig } from "vite";

export default defineConfig({
  base: "/decline/",
  plugins: [reactRouter()],
  // Publish the license notices of everything bundled into the site's scripts.
  build: { license: { fileName: "licenses.txt" } },
  // The pages read the catalog, examples and images from the rest of the repository.
  server: { fs: { allow: [".."] } },
  // The client reads its catalog from a path beside its own source, so it cannot be bundled.
  ssr: { external: ["@pwngh/decline"] },
});
