/**
 * A snapshot build is the same portal with no server under it: plain files a host like Tile can serve, reading
 * recorded answers instead of the engine (see `src/lib/api.ts`). The normal build is untouched by this switch.
 * Headers come from the server, so an exported build cannot set them; the host sends its own.
 */
const snapshot = process.env.NEXT_PUBLIC_SNAPSHOT === "1";

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Tests run their dev server with NEXT_DIST_DIR=.next-test so they never share .next with a live dev server.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  reactStrictMode: true,
  poweredByHeader: false,
  // the Next.js dev badge sits over the sidebar footer in demos
  devIndicators: false,
  ...(snapshot
    ? { output: "export", trailingSlash: true, images: { unoptimized: true } }
    : {
        async headers() {
          return [
            {
              source: "/:path*",
              headers: [
                { key: "X-Content-Type-Options", value: "nosniff" },
                { key: "X-Frame-Options", value: "DENY" },
                { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
              ],
            },
          ];
        },
      }),
};
export default nextConfig;
