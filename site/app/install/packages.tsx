import { Code } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { LanguageTabs } from "../components/language-tabs.tsx";
import { RichTable } from "../components/table.tsx";
import { to } from "../site.ts";
import type { InstallProps } from "./props.ts";

const GUIDES = "https://github.com/pwngh/decline/blob/main/docs/";

/** The packages, from their registries. */
export function Packages({ code }: InstallProps) {
  return (
    <section id="packages">
      <h2>Install a package</h2>
      <p>
        Add Decline to a JavaScript, Python or PHP app with its package manager. Each package includes the
        catalog, so lookups run locally.
      </p>
      <LanguageTabs
        name="packages-language"
        samples={[
          { choice: "JavaScript", panel: <Code {...code.javascript} /> },
          { choice: "Python", panel: <Code {...code.python} /> },
          { choice: "PHP", panel: <Code {...code.php} /> },
        ]}
      />
      <p>Each command installs the published package from npm, PyPI or Packagist.</p>
      <Code {...code.alias} />
      <p>
        Installs the same package under the name <code>decline</code>, for projects that import{" "}
        <code>"decline"</code>.
      </p>
      <p>
        The packages include{" "}
        <ExternalLink href={`${GUIDES}javascript.md#type-checking`}>TypeScript, Python and PHPStan types</ExternalLink>
        .
      </p>
      <RichTable
        label="What each package needs"
        columns={["Client", "Needs", "Load it with"]}
        rows={[
          ["JavaScript", "Node.js 22.12 or later.", <code>import {"{ decline }"} from "@pwngh/decline";</code>],
          ["Python", "Your app’s virtual environment.", <code>from decline import decline</code>],
          [
            "PHP",
            <>
              PHP 8.1 or later and an app with a <code>composer.json</code>.
            </>,
            <code>require_once __DIR__ . '/vendor/autoload.php';</code>,
          ],
        ]}
      />
      <p>
        <a href={to("docs/#offline-decide")}>Get a cited next step</a> in JavaScript, Python or PHP.
      </p>
    </section>
  );
}

/** Installs with no registry: from a checkout, from verified archives or from archives built here. */
export function Offline({ code }: InstallProps) {
  return (
    <>
      <section id="offline">
        <h2>Install offline</h2>
        <p>
          Install from a downloaded checkout or from verified release archives on a machine with no registry
          access. The installed clients make no network requests.
        </p>
        <Code {...code.checkout} />
        <p>
          Installs each package from the checkout at <code>/path/to/decline</code>, with no registry access.
        </p>
        <RichTable
          label="Offline install conditions"
          columns={["Case", "What to do"]}
          rows={[
            ["Every language", "Run the commands for your language in your app directory."],
            [
              "JavaScript tarball",
              <>
                Run <code>npm pack</code> in the checkout, then{" "}
                <code>npm install --offline /path/to/package.tgz</code> in your app.
              </>,
            ],
            [
              "Python from source",
              <>
                Add the checkout’s <code>clients/python</code> directory to <code>PYTHONPATH</code>.
              </>,
            ],
            [
              "PHP without Composer",
              <>
                Use <code>require_once '/path/to/decline/clients/php/decline.php';</code> in place of the Composer
                autoloader.
              </>,
            ],
            [
              "Upgraded checkout",
              <>
                Git’s automatic CRLF conversion can keep the old line endings in <code>data/catalog.json</code>,
                causing a SHA-256 mismatch. Move the file aside as a backup, run{" "}
                <code>git restore --worktree -- data/catalog.json</code>, then verify the repair with{" "}
                <code>python3 -B scripts/build_changelog.py --check</code>.
              </>,
            ],
          ]}
        />
      </section>
      <section id="release-archives">
        <h3>Install verified release archives</h3>
        <p>
          A signed release build creates <code>{"decline-<version>-verification.zip"}</code>, attached to the
          release alongside the standalone packages. It contains the ten release files, the attestation and
          both detached signatures. The{" "}
          <ExternalLink href={`${GUIDES}release-attestation.md`}>release attestation guide</ExternalLink> covers
          signing.
        </p>
        <Code {...code.verify} />
        <p>
          Extracts the ZIP into a new directory, then checks it from a trusted checkout with the two
          independently pinned public keys.
        </p>
        <RichTable
          label="Verification conditions"
          columns={["Condition", "Detail"]}
          rows={[
            [
              "Requires",
              "Both pinned public keys, both signatures, and both digests for every covered file. The attestation records SHA-384 and SHA3-512 for all ten files.",
            ],
            [
              "After it passes",
              <>
                Install the verified archives from <code>download/</code>.
              </>,
            ],
            [
              "A local build",
              <>
                Pass your build’s output directory in place of <code>download</code>.
              </>,
            ],
            [
              "Not enough",
              "An unsigned build is suitable for local package testing only. An OIDC or Sigstore envelope alone does not satisfy this verification policy.",
            ],
          ]}
        />
      </section>
      <section id="build-archives">
        <h3>Build the archives yourself</h3>
        <p>Build and test the four package archives from a Git checkout.</p>
        <Code {...code.build} />
        <p>
          Builds committed <code>HEAD</code> in a clean local checkout and installs all four archives before
          writing the bundle and its <code>manifest.json</code> to a new directory.
        </p>
        <RichTable
          label="Build conditions"
          columns={["Condition", "Detail"]}
          rows={[
            ["Tools", "Git, Node/npm, Python/pip/venv, PHP and Composer."],
            [
              "Signing",
              <>
                Add <code>--slh-key SLH_PRIVATE.pem --ml-key ML_PRIVATE.pem</code> and use OpenSSL 3.5 or later with
                both algorithms enabled. A signed build also creates the verification ZIP.
              </>,
            ],
            [
              "Matching bytes",
              "Rebuilding the same commit with the same package tools and compression libraries produces matching archives in the tested environments. Different toolchains can produce different bytes.",
            ],
          ]}
        />
      </section>
      <section id="air-gapped">
        <h3>Air-gapped machines</h3>
        <p>Once its files are on the machine, each route runs locally.</p>
        <RichTable
          label="Routes with no network"
          columns={["Route", "With no network"]}
          rows={[
            [<a href="#packages">Packages</a>, "Install from a checkout or from verified archives, as above."],
            [
              <a href="#cli">Command line</a>,
              <>
                <code>./node_modules/.bin/decline</code> after an offline npm install, or{" "}
                <code>node bin/decline.mjs</code> in a checkout.
              </>,
            ],
            [
              <a href="#mcp">MCP</a>,
              <>
                Register the <a href="#mcp-local">local installation</a>. The first <code>npx</code> run may
                download the package.
              </>,
            ],
            [
              <a href="#local-api">HTTP API</a>,
              <>
                <code>npm start</code> in the checkout.
              </>,
            ],
          ]}
        />
      </section>
    </>
  );
}
