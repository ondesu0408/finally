import type { NextConfig } from "next";

const backendUrl = process.env.BACKEND_URL ?? "http://localhost:8000";

/** Production builds are a static export; only `next dev` can proxy the API. */
const modeConfig: NextConfig =
  process.env.NODE_ENV === "production"
    ? { output: "export" }
    : {
        // Gzip in the dev proxy would hold back SSE events.
        compress: false,
        rewrites: async () => [
          { source: "/api/:path*", destination: `${backendUrl}/api/:path*` },
        ],
      };

const nextConfig: NextConfig = {
  ...modeConfig,
  turbopack: {
    root: __dirname,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
