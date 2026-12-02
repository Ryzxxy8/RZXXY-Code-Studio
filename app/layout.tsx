import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RZXXY Code Studio",
  description: "A personal browser-based coding workspace.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}