import type { Light, Ratio, ResultView } from "../types";

export type Tone = "ok" | "warn" | "bad" | "neutral";

export function ratioLight(result: ResultView, ratio: Ratio): Light | null {
  // mock lights belong to the mock company: next to this file's own ratios they would mislead
  const stub = result.stubbed_stages;
  if (stub.includes("benchmarks") && !stub.includes("ratios")) return null;
  return result.benchmarks?.ratios?.[ratio.key]?.light ?? null;
}
