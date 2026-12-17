// How much of the catalog the published merchant test vectors reach.
import fixtures from "../../../data/merchant-test-vectors.json";
import { allRows } from "../catalog.server.ts";

interface Outcome {
  reason?: string;
  baseAction?: string;
}

interface Expected extends Outcome {
  primary?: Outcome | null;
  signals?: { result: Outcome }[];
}

const outcomes = fixtures.cases.flatMap(({ expected }: { expected: Expected }) => [
  expected,
  expected.primary,
  ...(expected.signals ?? []).map(({ result }) => result),
]);

function reached(name: string, field: keyof Outcome) {
  const values = new Set<string>(allRows.map((row) => row[field]));
  const remaining = values.difference(new Set(outcomes.map((outcome) => outcome?.[field])));
  return {
    name,
    covered: values.size - remaining.size,
    total: values.size,
    remaining: [...remaining].sort(),
  };
}

export const COVERAGE = {
  cases: fixtures.cases.length,
  outcomes: [reached("reasons", "reason"), reached("actions", "baseAction")],
};
