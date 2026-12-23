import path from "node:path";
import { loadEnvConfig } from "@next/env";
import type { NextConfig } from "next";
import { productionModules, wabAssets } from "./lib/production-modules";

const workspaceRoot = path.resolve(__dirname, "../..");

// Un único .env en la raíz del monorepo (también lo usa la API).
loadEnvConfig(workspaceRoot, process.env.NODE_ENV !== "production", console, true);

const isDev = process.env.NODE_ENV !== "production";

// El navegador solo habla con este origen: las llamadas a la API y a Supabase Auth las hace el
// servidor de Next.js (server actions / componentes de servidor). Por eso connect-src es 'self'.
const contentSecurityPolicy = (recorder = false) => [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "media-src 'self' blob:",
  "font-src 'self' data:",
  `connect-src 'self'${isDev ? " ws:" : ""}${recorder ? " http://127.0.0.1:8768" : ""}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
  ...(isDev || recorder ? [] : ["upgrade-insecure-requests"]),
].join("; ");

const nextConfig: NextConfig = {
  turbopack: { root: workspaceRoot },
  outputFileTracingRoot: workspaceRoot,
  outputFileTracingIncludes: {
    "/produccion/*": [
      "../../tools/captia-local-v2/studio-{layers,music,speed,photos}.js",
      ...Object.values(productionModules).map(({ file }) => `../../tools/captia-local-v2/${file}`),
      ...Array.from(wabAssets, (file) => `../../tools/captia-local-v2/wireless-audio-bridge/${file}`),
    ],
  },
  outputFileTracingExcludes: {
    "/*": ["../../tools/captia-local-v2/{data,__pycache__,*-backups,.wab3-*}/**",
      "../../tools/captia-local-v2/**/{.env*,*.pem,*.key,*.sqlite*,*.db,*.mp4,*.webm,*.wav,*.backup-*}"],
  },
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/media/:id", destination: "/api/production-media/media/:id" },
      { source: "/api/lab/audio/:id", destination: "/api/production-media/lab/:id" },
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: contentSecurityPolicy() },
          { key: "X-Captia-Version", value: "6.0" },
          { key: "X-Captia-Revision", value: process.env.VERCEL_GIT_COMMIT_SHA || "unknown" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }]),
        ],
      },
      {
        source: "/mobile/index.html",
        headers: [{ key: "Permissions-Policy", value: "camera=(self), microphone=(self), geolocation=()" }],
      },
      {
        source: "/produccion/recorder-pro",
        headers: [{ key: "Content-Security-Policy", value: contentSecurityPolicy(true) }, {key:'Permissions-Policy',value:'camera=(self), microphone=(self), geolocation=()'}],
      },
    ];
  },
};

export default nextConfig;
