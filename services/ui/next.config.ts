import type { NextConfig } from "next";

// Minimal config for the SSE proxy (plan Task 9, step 4).
const nextConfig: NextConfig = {
  // Runs with `node server.js` in the runner image, so node_modules is not needed.
  output: "standalone",
  // Turn off Next's gzip compression: compression can buffer SSE and make the page "hang".
  compress: false,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
