import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "DocuMind AI - Document Intelligence",
  description: "Intelligent document processing, financial verification and reconciliation",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body style={{ ["--font-sans" as string]: "Inter, 'Segoe UI', system-ui, -apple-system, sans-serif", ["--font-mono" as string]: "'JetBrains Mono', Consolas, monospace" }}>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
