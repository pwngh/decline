import siteLinks from "../../../scripts/site_links.json";
import { categoryProviders, dataVersion } from "../catalog.server.ts";
import { CodeTable } from "../components/code-table.tsx";
import { useCopy } from "../components/copy.tsx";
import { OfficialLinks } from "../components/official-links.tsx";
import { PageHeader } from "../components/page-header.tsx";
import { CATEGORIES } from "../content/catalog.ts";
import { pageMeta, to } from "../site.ts";
import type { Route } from "./+types/category";

export function loader({ params }: Route.LoaderArgs) {
  const category = CATEGORIES[params.slug];
  if (!category) throw new Response(null, { status: 404 });
  return {
    category,
    providers: categoryProviders(category),
    links: (siteLinks.categories as Record<string, string[][]>)[params.slug],
    version: dataVersion,
  };
}

export function meta({ loaderData: { category }, params }: Route.MetaArgs) {
  return pageMeta(category.title, category.guidance, `categories/${params.slug}/`);
}

export default function CategoryPage({ loaderData }: Route.ComponentProps) {
  const { category, providers, links, version } = loaderData;
  const [copy, copyStatus] = useCopy();
  const total = providers.reduce((sum, { count }) => sum + count, 0);

  return (
    <div className="catalog-page">
      <PageHeader section="Decline Categories" title={category.title} />
      <p className="lead">{category.guidance}</p>
      <OfficialLinks links={links} />
      <p className="meta">
        {`${total.toLocaleString("en-US")} matching codes · `}
        <code>{`${category.field} = ${category.value}`}</code>
      </p>
      <nav className="profile-links" id="providers" tabIndex={-1} aria-label="Providers on this page">
        <ul>
          {providers.map(({ provider, count }) => (
            <li key={provider.id}>
              <a href={`#provider-${provider.slug}`}>
                {`${provider.name} (${count.toLocaleString("en-US")})`}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      {providers.map(({ provider, sections }) => (
        <section
          key={provider.id}
          className="category-provider"
          id={`provider-${provider.slug}`}
          aria-labelledby={`heading-provider-${provider.slug}`}
          tabIndex={-1}
        >
          <div className="provider-heading">
            <h2 id={`heading-provider-${provider.slug}`}>{provider.name}</h2>
            <a href="#providers" aria-label="Top of provider list">
              ↑ Top
            </a>
          </div>
          {sections.map((section) => (
            <div key={section.anchor}>
              <h3>
                <a href={to(`providers/${provider.slug}/#${section.anchor}`)}>
                  <code>{`${section.api} / ${section.field}`}</code>
                </a>
              </h3>
              <CodeTable
                provider={provider}
                section={section}
                label={`${provider.name} / ${section.field}`}
                version={version}
                onCopy={copy}
              />
            </div>
          ))}
        </section>
      ))}
      {copyStatus}
    </div>
  );
}
