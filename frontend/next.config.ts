import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Lets `next build` write somewhere other than .next (which `next dev` uses), e.g. NEXT_DIST_DIR=.next-build.
  ...(process.env.NEXT_DIST_DIR ? { distDir: process.env.NEXT_DIST_DIR } : {}),
};

export default nextConfig;
