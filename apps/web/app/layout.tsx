import type { Metadata } from "next";
import { Noto_Sans_Thai } from "next/font/google";
import "../styles.css";

const thai = Noto_Sans_Thai({ subsets: ["thai", "latin"], variable: "--font-thai", display: "swap" });

export const metadata: Metadata = {
  title: "Migration Validation Workbench",
  description: "ตรวจข้อมูลหลัง migration ให้เห็นหลักฐานทุกแถว",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="th" className={thai.variable}>
      <body><a className="skip-link" href="#main">ข้ามไปยังเนื้อหาหลัก</a>{children}</body>
    </html>
  );
}
