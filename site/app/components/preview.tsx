import type { ReactNode } from "react";

interface PreviewProps {
  id: string;
  title: ReactNode;
  children: ReactNode;
}

/**
 * Explains one name on the page. A button with `popovertarget="fields-<id>"` opens it, so it needs
 * no script.
 */
export function Preview({ id, title, children }: PreviewProps) {
  return (
    <div popover="auto" id={`fields-${id}`} className="preview">
      <h3>{title}</h3>
      {children}
    </div>
  );
}
