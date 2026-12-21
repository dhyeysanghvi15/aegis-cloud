import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/inter";
import "./globals.css";

export const metadata: Metadata = {
  title: "Aegis · Cloud decision workspace",
  description: "Connect AWS and Azure spend with demand, security evidence and operating decisions in an interactive synthetic portfolio.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
