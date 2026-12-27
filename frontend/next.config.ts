import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // A self-contained server for the Docker image (see Dockerfile).
  output: "standalone",
  poweredByHeader: false,
  // Pure-HTML Route Handlers read globals.css once at startup to inline it without drift.
  outputFileTracingIncludes: {
    "/bills": ["./src/app/globals.css"],
    "/bills/[bill]": ["./src/app/globals.css"],
    "/questions/[question]": ["./src/app/globals.css"],
  },
};

export default nextConfig;
