/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "export",
  basePath: "/aegis-cloud",
  trailingSlash: true,
  devIndicators: false,
  env: { NEXT_PUBLIC_SNAPSHOT: "/aegis-cloud/snapshot.json" },
  experimental: { cpus: 2 },
};

export default nextConfig;
