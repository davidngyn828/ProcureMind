import type { NextConfig } from "next";

const api = process.env.API_URL ?? "http://127.0.0.1:8010";

const config: NextConfig = {
  output: "standalone",
  // Same origin for the browser, so the session cookie just works.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${api}/api/v1/:path*` }];
  },
};

export default config;
