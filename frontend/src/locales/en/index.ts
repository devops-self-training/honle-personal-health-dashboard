import { common } from "./common";
import { settings } from "./settings";
import { health } from "./health";
import { training } from "./training";
import { dashboard } from "./dashboard";
import { landing } from "./landing";

/** English is the source: its keys are the MessageKey type, and each Vietnamese file must cover them all. */
export const en = { ...common, ...settings, ...health, ...training, ...dashboard, ...landing } as const;
