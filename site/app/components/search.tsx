import { useCallback, useEffect, useRef, useState, type ComponentType } from "react";
import { flushSync } from "react-dom";
import type { SearchDialogProps, SearchRequest } from "./search-dialog.tsx";

let dialogModule: Promise<ComponentType<SearchDialogProps>> | undefined;

/** The dialog's code arrives the first time someone reaches for search. */
function loadDialog() {
  dialogModule ??= import("./search-dialog.tsx").then(
    (module) => module.default,
    (error: unknown) => {
      dialogModule = undefined;
      throw error;
    },
  );
  return dialogModule;
}

/** Opens code search from anywhere on the page, with a query or codes to compare already filled in. */
export function openSearch(request: Partial<SearchRequest> = {}) {
  document.dispatchEvent(new CustomEvent("decline:search", { detail: request }));
}

/**
 * The button that opens code search, and the `/`, Ctrl+K and Cmd+K shortcuts. A `?q=` link opens
 * search with that query.
 */
export function SearchButton() {
  const button = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const isOpen = useRef(false);
  const [request, setRequest] = useState<SearchRequest | null>(null);
  const [Dialog, setDialog] = useState<ComponentType<SearchDialogProps> | null>(null);
  const [failed, setFailed] = useState(false);

  const close = useCallback((restoreFocus: boolean) => {
    isOpen.current = false;
    setRequest(null);
    if (restoreFocus) returnFocus.current?.focus({ preventScroll: true });
  }, []);

  const open = useCallback(
    (next: Partial<SearchRequest> = {}) => {
      if (isOpen.current) {
        document.querySelector<HTMLInputElement>(".search-dialog [role=combobox]")?.focus();
        return;
      }
      const active = document.activeElement;
      returnFocus.current = active instanceof HTMLElement && active !== document.body ? active : button.current;
      isOpen.current = true;
      setFailed(false);
      setRequest({ query: "", picks: [], ...next });
      loadDialog().then(
        (component) => setDialog(() => component),
        () => {
          close(false);
          setFailed(true);
        },
      );
    },
    [close],
  );

  useEffect(() => {
    if (!failed) return;
    const timer = setTimeout(() => setFailed(false), 6000);
    return () => clearTimeout(timer);
  }, [failed]);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.altKey || event.repeat || isOpen.current) return;
      const target = event.target;
      if (target instanceof Element && target.closest("input, textarea, select, [contenteditable]:not([contenteditable=false])")) {
        return;
      }
      const command = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k";
      if (command || (event.key === "/" && !event.ctrlKey && !event.metaKey)) {
        event.preventDefault();
        open();
      }
    }
    function onRequest(event: Event) {
      open((event as CustomEvent<Partial<SearchRequest>>).detail);
    }
    // A page restored from the back-forward cache starts with search closed and empty.
    function onHide() {
      if (isOpen.current) flushSync(() => close(false));
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("decline:search", onRequest);
    addEventListener("pagehide", onHide);
    const query = new URLSearchParams(location.search).get("q");
    if (query) open({ query: query.slice(0, 256) });
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("decline:search", onRequest);
      removeEventListener("pagehide", onHide);
    };
  }, [open, close]);

  return (
    <>
      <button
        ref={button}
        type="button"
        className="search-trigger"
        aria-haspopup="dialog"
        aria-keyshortcuts="Control+K Meta+K /"
        onClick={() => open()}
        onPointerEnter={() => void loadDialog().catch(() => {})}
      >
        Search codes <kbd aria-hidden="true">/</kbd>
      </button>
      <span className="copy-notice search-notice" role="status">
        {failed && "Search could not load. Try again, or reload the page."}
      </span>
      {request && Dialog && <Dialog request={request} onClose={close} />}
    </>
  );
}
