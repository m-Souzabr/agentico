import type { ReactNode } from "react";

export const metadata = {
  title: "Agentico",
  description: "O que a reforma tributária muda para cada cliente do escritório",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
