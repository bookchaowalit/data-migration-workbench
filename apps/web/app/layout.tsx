import type { Metadata } from "next";
import { thai, preloadFonts } from "./fonts";
import "../styles.css";

export const metadata: Metadata = {
  title: "Migration Validation Workbench",
  description: "ตรวจข้อมูลหลัง migration ให้เห็นหลักฐานทุกแถว",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  preloadFonts(thai);
  return (
    <html lang="th" className={thai.variable}>
      <body><a className="skip-link" href="#main">ข้ามไปยังเนื้อหาหลัก</a>{children}</body>
    </html>
  );
}
