import { plural, stopsEarly } from "./outcome.ts";
import type { InvalidView } from "./types.ts";

export interface ReadNoticeProps {
  view: InvalidView;
  /** Read the text again with its open brackets closed. */
  onClose(): void;
  /** Select the line where reading stopped, in the box. */
  onGoToLine(line: number, from: HTMLButtonElement): void;
}

/** What can be done about JSON that cannot be read: close the brackets it leaves open, or go to its mistake. */
export function ReadNotice({ view: { error }, onClose, onGoToLine }: ReadNoticeProps) {
  if (stopsEarly(error) && !error.closable) return null;
  return (
    <div className="read-notice">
      {stopsEarly(error) ? (
        <button type="button" className="close-brackets" onClick={onClose}>
          {`Close ${plural(error.open, "bracket", "brackets")} and read`}
        </button>
      ) : (
        <button type="button" className="goto-line" onClick={(event) => onGoToLine(error.line, event.currentTarget)}>
          {`Go to line ${error.line}`}
        </button>
      )}
    </div>
  );
}
