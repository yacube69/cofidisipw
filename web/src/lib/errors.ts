import type { ResultView } from "../types";

/** The error of a file whose statements were not found. The words are those of `stage_locate` (src/pipeline.py);
 *  tests/test_web_contract.py fails when the two differ. */
export const NO_STATEMENTS = "locate: no balance sheet or income statement found";

/** Nothing was found in the file, so a person who knows the pages can enter them (CIPW-46). */
export const noStatements = (result: Pick<ResultView, "errors">) => (result.errors[0] ?? "").startsWith(NO_STATEMENTS);
