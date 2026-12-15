/**
 * A snapshot build is the same portal with no server under it: plain files a host like Tile can serve, reading
 * recorded answers instead of the engine (see `src/lib/api.ts`). The normal build is untouched by this switch.
 * Headers come from the server, so an exported build cannot set them; the host sends its own.
 */
const snapshot = process.env.NEXT_PUBLIC_SNAPSHOT === "1";

/**
 * A frozen copy is not served from the root of a host: Tile puts it under /view/<slug>/ and injects a
 * <base> there. A host can only rewrite the addresses written in the HTML and the CSS; the ones Next
 * carries inside its own payload — the stylesheet, the icon, the chunk of each screen — are JavaScript
 * strings and stay pointing at the root, where they 404. Every so often the one that fails is the chunk
 * of the screen, and React replaces the page with "Application error" (ADR-0060).
 *
 * So the files are asked for relatively, which is what Tile's own documentation asks for: a relative
 * address resolves against the injected <base> on every screen, whatever the slug, so nothing has to be
 * rewritten and the copy does not need to know its address when it is built.
 */
const relativeAssets = { assetPrefix: "." };

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Tests run their dev server with NEXT_DIST_DIR=.next-test so they never share .next with a live dev server.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  reactStrictMode: true,
  poweredByHeader: false,
  // the Next.js dev badge sits over the sidebar footer in demos
  devIndicators: false,
  ...(snapshot
    ? { output: "export", trailingSlash: true, images: { unoptimized: true }, ...relativeAssets }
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
