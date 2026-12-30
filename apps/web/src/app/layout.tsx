import type { Metadata } from "next";
import { Hanken_Grotesk, JetBrains_Mono } from "next/font/google";
import type { ReactNode } from "react";
import "./globals.css";

const hanken = Hanken_Grotesk({ subsets: ["latin"], variable: "--fonte-hanken", display: "swap" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--fonte-jetbrains", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Agentico", template: "%s · Agentico" },
  description: "O que a reforma tributária muda para cada cliente do escritório e o que fazer a respeito",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR" className={`${hanken.variable} ${jetbrains.variable}`}>
      <body>{children}</body>
    </html>
  );
}
