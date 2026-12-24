import type { NextConfig } from "next";

// Plain files, served by the Python server together with the API.
const config: NextConfig = {
  output: "export",
  reactStrictMode: true,
  // Makes privacy/index.html, which the server finds without extra rules.
  trailingSlash: true,
};

export default config;
