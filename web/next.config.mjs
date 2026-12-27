export default {
  devIndicators: false,
  async rewrites() {
    const base = process.env.GENIE_API || "http://127.0.0.1:8000";
    return [{source: "/api/:path*", destination: base + "/api/:path*"}];
  }
};
