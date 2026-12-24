import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  turbopack: {
    root: __dirname,
  },
  allowedDevOrigins: ["472ab1db.r7.cpolar.top", "8aaabc4.r7.cpolar.top", "2e2424d6.r7.cpolar.top", "localhost"],
};

export default nextConfig;
