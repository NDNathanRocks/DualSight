import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  async headers() {
    const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    // The private study library can live on a different backend (e.g. a Hugging Face Space).
    const study = process.env.NEXT_PUBLIC_STUDY_API_URL ?? "";
    // `next dev` runs its hot-reload runtime through eval(); without this the page never hydrates locally.
    // Production builds don't eval, so deployed sites keep the strict policy.
    const devEval = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
    const csp = [
      "default-src 'self'",
      `script-src 'self' 'unsafe-inline'${devEval}`, // Next injects inline bootstrap scripts
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data: blob:",
      "font-src 'self' data:",
      `connect-src 'self' ${api} ${study}`.trim(),
      "object-src 'none'",
      "base-uri 'self'",
      "form-action 'self'",
      "frame-ancestors 'self'",
    ].join("; ");
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          // camera=() doesn't affect <input capture> (the OS camera app), which is how the study page takes photos.
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
  // The browser talks to the FastAPI backend directly (NEXT_PUBLIC_API_URL): a Next rewrite proxy would buffer SSE.
};

export default nextConfig;
