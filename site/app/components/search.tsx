import { useCallback, useEffect, useRef, useState, type ComponentType } from "react";
import { flushSync } from "react-dom";
import { to } from "../site.ts";
import type { SearchDialogProps, SearchRequest } from "./search-dialog.tsx";

/**
 * The homepage's inspector, for search and Side by side to hand a catalog row or an operation to. Other pages
 * have none, so search reads a row in its own dialog there. It lives in this module, which every page loads,
 * so it adds no file to load.
 */
export interface InspectTarget {
  /** Puts a response that reproduces the row in the box, or its code, and shows its decision. */
  load(rowId: string, from: "palette" | "pair"): void;
  /** Chooses an operation in the menu. */
  setOperation(value: string): void;
  focus(): void;
  /** The operations the menu offers. */
  operations: readonly { value: string; label: string }[];
}

let target: InspectTarget | null = null;

/** The homepage's inspector registers while it is mounted. */
export function registerTarget(next: InspectTarget) {
  target = next;
  return () => void (target = null);
}

export const inspectTarget = () => target;

let dialogModule: Promise<ComponentType<SearchDialogProps>> | undefined;
/** Whether `/` opens search. The dialog turns it off for this tab, in memory only. */
let slashOn = true;

/** The dialog's code arrives the first time someone reaches for search. */
function loadDialog() {
  if (!dialogModule) {
    const loading = import("./search-dialog.tsx").then((module) => module.default);
    // A failed load, of the code or of its styles, is forgotten so the next try asks again.
    loading.catch(() => {
      if (dialogModule === loading) dialogModule = undefined;
    });
    dialogModule = loading;
  }
  return dialogModule;
}

/** The narrow screen menu, when it is open. Opening a modal dialog closes it. */
function openMenu() {
  try {
    const menu = document.getElementById("sections");
    return menu?.matches(":popover-open") ? menu : null;
  } catch {
    // A browser without popovers shows the menu in the page.
    return null;
  }
}

/**
 * Opens code search from anywhere on the page, with a query or codes to compare already filled in. Focus returns to
 * `from` when search closes, since Safari does not focus a button that is clicked.
 */
export function openSearch(request: Partial<SearchRequest> = {}, from?: HTMLElement) {
  (from ?? document).dispatchEvent(new CustomEvent("decline:search", { bubbles: true, detail: request }));
}

/**
 * The button that opens code search, and the `/`, Ctrl+K and Cmd+K shortcuts. A `?q=` link opens
 * search with that query.
 */
export function SearchButton() {
  const button = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const menu = useRef<HTMLElement | null>(null);
  const isOpen = useRef(false);
  const [ready, setReady] = useState(false);
  const [request, setRequest] = useState<SearchRequest | null>(null);
  const [Dialog, setDialog] = useState<ComponentType<SearchDialogProps> | null>(null);
  const [failed, setFailed] = useState(false);
  const [slash, setSlash] = useState(slashOn);

  const close = useCallback((restoreFocus: boolean) => {
    isOpen.current = false;
    setRequest(null);
    const reopen = menu.current;
    menu.current = null;
    if (!restoreFocus) return;
    if (reopen?.isConnected && !reopen.matches(":popover-open")) reopen.showPopover();
    returnFocus.current?.focus({ preventScroll: true });
  }, []);

  const open = useCallback(
    (next: Partial<SearchRequest> = {}, from?: HTMLElement) => {
      if (isOpen.current) {
        document.querySelector<HTMLInputElement>(".search-dialog [role=combobox]")?.focus();
        return;
      }
      const active = document.activeElement;
      returnFocus.current = from ?? (active instanceof HTMLElement && active !== document.body ? active : button.current);
      menu.current = openMenu();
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

  useEffect(() => setReady(true), []);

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
      if (command || (event.key === "/" && slashOn && !event.ctrlKey && !event.metaKey)) {
        event.preventDefault();
        open();
      }
    }
    function onRequest(event: Event) {
      open((event as CustomEvent<Partial<SearchRequest>>).detail, event.target instanceof HTMLElement ? event.target : undefined);
    }
    // A page restored from the back-forward cache starts with search closed and empty.
    function onHide() {
      if (isOpen.current) flushSync(() => close(false));
    }
    // An `#inspect=` link from the old site names catalog rows, never a response. A receipt's link opens the
    // inspector here, except on the homepage, whose own inspector reads it.
    function onHash() {
      if (location.hash.startsWith("#inspect=")) open({ shared: location.hash });
      else if (location.hash.startsWith("#receipt=") && location.pathname !== to("")) open({ link: location.hash.slice(1) });
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("decline:search", onRequest);
    addEventListener("pagehide", onHide);
    addEventListener("hashchange", onHash);
    const query = new URLSearchParams(location.search).get("q");
    if (query) open({ query: query.slice(0, 256) });
    else onHash();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("decline:search", onRequest);
      removeEventListener("pagehide", onHide);
      removeEventListener("hashchange", onHash);
    };
  }, [open, close]);

  return (
    <>
      <button
        ref={button}
        type="button"
        className="search-trigger"
        aria-haspopup="dialog"
        aria-keyshortcuts={slash ? "Control+K Meta+K /" : "Control+K Meta+K"}
        data-ready={ready ? "" : undefined}
        onClick={() => open()}
        onPointerEnter={() => void loadDialog().catch(() => {})}
      >
        {/* One box for the words, so a wide button keeps them together and puts the shortcut at its end. */}
        <span>
          Search<span className="search-more"> codes</span>
        </span>{" "}
        {slash && <kbd aria-hidden="true">/</kbd>}
      </button>
      <span className="copy-notice search-notice" role="status">
        {failed && "Search could not load. Try again, or reload the page."}
      </span>
      {request && Dialog && <Dialog request={request} onClose={close} slash={slash} onSlash={(on) => setSlash((slashOn = on))} />}
    </>
  );
}
