import type { NextConfig } from "next";

// Plain files, served by the Python server together with the API.
const config: NextConfig = { output: "export", reactStrictMode: true };

export default config;
