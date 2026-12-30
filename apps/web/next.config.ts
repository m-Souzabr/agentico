import type { NextConfig } from "next";

const config: NextConfig = {
  // O padrão (1 MB) barraria balancetes, SPED e lotes de XML. A API também limita (50 MB por arquivo, 300 MB por envio).
  experimental: { serverActions: { bodySizeLimit: "100mb" } },
};

export default config;
