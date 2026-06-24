import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "交易风控台",
  description: "电力交易风险量化与智能决策控制台"
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
