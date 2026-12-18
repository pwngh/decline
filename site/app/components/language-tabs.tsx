import { useEffect, useRef, type ReactNode } from "react";
import { chooseLanguage, showLanguage, useLanguage, type Choice } from "../language.ts";
import { RadioTabs } from "./radio-tabs.tsx";

export interface Sample {
  choice: Choice;
  panel: ReactNode;
}

interface LanguageTabsProps {
  /** The radios' name, unique on the page. */
  name: string;
  label?: string;
  /** One panel for each language the call really has, the first shown until a visitor picks. */
  samples: Sample[];
  /** Languages this set shows on its page only: a pick of one is never kept, and switches only the sets that offer it. */
  local?: readonly Choice[];
}

/**
 * Tabs for the same call in each language it has. Every set on every page follows one choice: a pick here
 * switches them all, and the next page opens on it. A choice this set does not offer leaves it on its
 * first language, and stays chosen for the sets that do offer it.
 */
export function LanguageTabs({ name, label = "Language", samples, local = [] }: LanguageTabsProps) {
  const offered = samples.map(({ choice }) => choice);
  const shown = useLanguage(offered);
  const group = useRef<HTMLDivElement>(null);
  const pick = (index: number) => (local.includes(offered[index]!) ? showLanguage : chooseLanguage)(offered[index]!);
  useEffect(() => {
    // A tab picked before the scripts arrived stays checked through hydration, so it counts as a pick.
    const radios = [...(group.current?.querySelectorAll<HTMLInputElement>(":scope > input") ?? [])];
    const picked = radios.findIndex((radio) => radio.checked);
    if (picked > 0) pick(picked);
  }, []);
  return (
    <RadioTabs
      ref={group}
      className="language-tabs"
      name={name}
      label={label}
      tabs={samples.map(({ choice, panel }) => ({ title: choice, panel }))}
      checked={offered.indexOf(shown)}
      onChoose={pick}
    />
  );
}
