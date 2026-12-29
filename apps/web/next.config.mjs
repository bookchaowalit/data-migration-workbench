// File names in public/fonts hold a content hash (app/fonts.css).
const FONT_CACHE = {
  source: '/fonts/:file*',
  headers: [{ key: 'Cache-Control', value: 'public, max-age=31536000, immutable' }],
};

/** @type {import('next').NextConfig} */
const nextConfig = {
  async headers() {
    return [FONT_CACHE];
  },
  reactStrictMode: true,
};

export default nextConfig;
