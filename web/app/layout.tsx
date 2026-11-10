import type { Metadata } from "next";
import type { ReactNode } from "react";

import { Shell } from "@/components/Shell";
import { AuthProvider } from "@/lib/auth";

import "./globals.css";

export const metadata: Metadata = {
  title: "Trợ lý nhà máy thủy điện",
  description: "Tra cứu tài liệu, bảng điều hành và hỗ trợ hành chính",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="vi">
      <body>
        <AuthProvider>
          <Shell>{children}</Shell>
        </AuthProvider>
      </body>
    </html>
  );
}
