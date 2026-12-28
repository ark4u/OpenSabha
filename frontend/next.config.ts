import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // A self-contained server for the Docker image (see Dockerfile).
  output: "standalone",
  poweredByHeader: false,
  // Photos are served as our own small copies via /photos/[key] (plain <img>),
  // so Next's image optimizer and its sharp/libvips binaries are not shipped.
  images: { unoptimized: true },
  outputFileTracingExcludes: {
    "next-server": ["./node_modules/sharp/**/*", "./node_modules/@img/**/*"],
  },
};

export default nextConfig;
