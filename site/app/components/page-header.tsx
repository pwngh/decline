export function PageHeader({ section, title }: { section: string; title: string }) {
  return (
    <header className="page-header">
      <p className="eyebrow">{section}</p>
      <h1 id="page-heading">{title}</h1>
    </header>
  );
}
