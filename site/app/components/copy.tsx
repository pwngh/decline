import { useCallback, useEffect, useState } from "react";

/**
 * Copies text and reports it. A browser can refuse clipboard access even after a click, so the
 * notice then offers the text for the system's own copy command.
 */
export function useCopy() {
  const [notice, setNotice] = useState<{ done?: string; manual?: string }>({});

  const copy = useCallback(async (text: string, done: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setNotice({ done });
    } catch {
      setNotice({ manual: text });
    }
  }, []);

  useEffect(() => {
    if (!notice.done) return;
    const timer = setTimeout(() => setNotice({}), 3000);
    return () => clearTimeout(timer);
  }, [notice]);

  const status = (
    <div className="copy-notice" role="status">
      {notice.done}
      {notice.manual && (
        <label>
          Use your system copy command.{" "}
          <textarea
            readOnly
            autoFocus
            rows={1}
            value={notice.manual}
            onFocus={(event) => event.target.select()}
            onBlur={() => setNotice({})}
          />
        </label>
      )}
    </div>
  );
  return [copy, status] as const;
}
