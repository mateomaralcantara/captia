// Validate Supra Studio's classic scripts as served by server.py and the web route.
import { readFileSync } from "node:fs";
import { Linter } from "eslint";
import js from "@eslint/js";
import globals from "globals";

const root = new URL("../tools/captia-local-v2/", import.meta.url);
const read = (name) => readFileSync(new URL(name, root), "utf8");
const marker = "/*STUDIO_LAYERS*/";
const page = read("studio-pro.html");

if (page.split(marker).length !== 2) {
  throw new Error("Expected exactly one Supra Studio extension marker.");
}

const order = ["layers", "music", "speed", "photos"];
const fragments = order.map((name) => read(`studio-${name}.js`));
const featureFlag = "/*EXPORT_FILTERS*/false";
if (fragments[0].split(featureFlag).length !== 2) {
  throw new Error("Expected exactly one Supra Studio export feature flag.");
}
fragments[0] = fragments[0].replace(featureFlag, "true");
const assembled = page.replace(marker, () => fragments.join("\n"));
const scripts = [...assembled.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)]
  .filter((match) => !/\bsrc\s*=/.test(match[1]))
  .map((match) => match[2]);
if (!scripts.some((script) => script.includes(fragments[0]))) {
  throw new Error("Supra Studio extensions are missing from the inline script.");
}

// Classic scripts share browser globals and declarations; the extensions also
// share the surrounding S3 closure. Concatenation preserves that scope.
const linter = new Linter();
const messages = linter.verify(scripts.join("\n"), [{
  ...js.configs.recommended,
  languageOptions: { sourceType: "script", ecmaVersion: "latest", globals: globals.browser },
}]);
for (const message of messages) {
  console.error(`studio-pro.html (assembled):${message.line}:${message.column} ${message.message} [${message.ruleId ?? "parse"}]`);
}
if (messages.length) process.exitCode = 1;
else console.log("Supra Studio: assembled browser scripts passed ESLint.");
