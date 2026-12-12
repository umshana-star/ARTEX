import type { NextConfig } from "next";

/**
 * The browser only talks to this app. Server code and the /api/artex route
 * handler talk to FastAPI at ARTEX_API_URL (default: local uvicorn).
 */
const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  env: {
    ARTEX_API_URL: process.env.ARTEX_API_URL ?? "http://127.0.0.1:8000",
  },
};

export default nextConfig;
