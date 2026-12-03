import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/geist";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "HR Hub · Iberia", template: "%s · HR Hub" },
  description: "HR analytics of Iberia in one place: chargeability today, supply and demand, headcount plan and talent acquisition next.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
