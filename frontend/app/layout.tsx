import type { Metadata, Viewport } from "next";
import { Cormorant_Garamond, Inter, Source_Serif_4 } from "next/font/google";

import "./globals.css";

const cormorant = Cormorant_Garamond({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-cormorant",
});
const sourceSerif = Source_Serif_4({ subsets: ["latin"], variable: "--font-source-serif" });
const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  title: "Lee Kuan Yew AI: An Interactive Historical Persona (AI simulation)",
  description:
    "An AI simulation informed by Lee Kuan Yew's documented speeches, writings and philosophy. " +
    "Responses are AI-generated and are not authentic statements by Lee Kuan Yew.",
};

export const viewport: Viewport = {
  themeColor: "#0c1322",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${cormorant.variable} ${sourceSerif.variable} ${inter.variable}`}>
      <body>{children}</body>
    </html>
  );
}
