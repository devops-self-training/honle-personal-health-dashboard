import { common } from "./common";
import { settings } from "./settings";
import { health } from "./health";
import { training } from "./training";
import { dashboard } from "./dashboard";
import { landing } from "./landing";

export const vi = { ...common, ...settings, ...health, ...training, ...dashboard, ...landing };
