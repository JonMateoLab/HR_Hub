import type { Metadata } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Methodology & data quality · HR Hub Iberia",
  description: "What every area reads, how each figure is defined, what it cannot say, and the data quality checks of the files loaded now.",
};

export default function MethodologyLayout({ children }: { children: ReactNode }) {
  return children;
}
