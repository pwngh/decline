import { Fragment, type ReactNode, type Ref } from "react";

export interface Tab {
  /** The tab's name, which its radio carries as its value. */
  title: string;
  /** What the tab shows in place of its title, such as a status with its dot. */
  label?: ReactNode;
  panel: ReactNode;
}

interface RadioTabsProps {
  /** The radios' name. Each radio's id is `<name>-<index>` and its panel's is `<name>-panel-<index>`. */
  name: string;
  label: string;
  tabs: Tab[];
  /** The checked tab, for tabs that follow a choice kept elsewhere. Without it the first tab starts checked. */
  checked?: number;
  onChoose?: (index: number) => void;
  /** The tab that matches the receipt: a dot marks its label, and the note `<name>-matched` describes its radio. */
  matched?: number;
  className?: string;
  ref?: Ref<HTMLDivElement>;
}

/** Tabs made of radio buttons, so each panel opens without scripts. */
export function RadioTabs({ name, label, tabs, checked, onChoose, matched, className, ref }: RadioTabsProps) {
  return (
    <div ref={ref} className={className ? `radio-tabs ${className}` : "radio-tabs"} role="group" aria-label={label}>
      {tabs.map(({ title, label: shown, panel }, i) => (
        <Fragment key={title}>
          {/* Firefox otherwise checks the radio checked last when the page reloads, which language tabs would take
              for a pick made before the scripts arrived. */}
          <input
            type="radio"
            id={`${name}-${i}`}
            name={name}
            value={title}
            autoComplete="off"
            aria-controls={`${name}-panel-${i}`}
            aria-describedby={i === matched ? `${name}-matched` : undefined}
            {...(checked === undefined
              ? { defaultChecked: i === 0 }
              : { checked: i === checked, onChange: () => onChoose?.(i) })}
          />
          <label htmlFor={`${name}-${i}`} data-tab="" className={i === matched ? "matches-receipt" : undefined}>
            {shown ?? title}
          </label>
          <div className="radio-panel" id={`${name}-panel-${i}`}>
            {panel}
          </div>
        </Fragment>
      ))}
    </div>
  );
}
