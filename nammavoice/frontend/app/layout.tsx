import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NammaVoice | நம்ம ஊர், நம்ம குரல்",
  description: "Tamil-first, Wispr-assisted civic complaint demo for Chennai. No LLM.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ta"><body>{children}</body></html>;
}
