"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import type { FormEvent, ReactNode } from "react";

import { authMode, useAuth } from "@/lib/auth";

const LINKS = [
  { href: "/chat", label: "Tra cứu kỹ thuật" },
  { href: "/hr", label: "Hỏi đáp hành chính" },
  { href: "/tickets", label: "Phiếu yêu cầu" },
  { href: "/dashboard", label: "Bảng điều hành" },
  { href: "/documents", label: "Tài liệu" },
  { href: "/kpi", label: "KPI", kpi: true },
  { href: "/zalo", label: "Liên kết Zalo" },
];

function DevLogin() {
  const { signIn } = useAuth();
  const [user, setUser] = useState("nv1");
  const [roles, setRoles] = useState("truc_ca,ky_thuat,hanh_chinh");
  const [employee, setEmployee] = useState("NV001");

  function submit(event: FormEvent) {
    event.preventDefault();
    void signIn({ user, roles, employee });
  }

  return (
    <form className="card" onSubmit={submit} style={{ maxWidth: 480 }}>
      <h2>Đăng nhập (chế độ phát triển)</h2>
      <label>
        Mã người dùng
        <input value={user} onChange={(e) => setUser(e.target.value)} required />
      </label>
      <label>
        Vai trò (phân cách bằng dấu phẩy)
        <input value={roles} onChange={(e) => setRoles(e.target.value)} />
      </label>
      <label>
        Mã nhân viên
        <input value={employee} onChange={(e) => setEmployee(e.target.value)} />
      </label>
      <button type="submit">Vào hệ thống</button>
    </form>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { profile, ready, error, signIn, signOut } = useAuth();
  const signedOut = ready && profile === null && pathname !== "/callback";

  return (
    <>
      <header className="top">
        <strong>Trợ lý nhà máy thủy điện</strong>
        {profile && (
          <nav>
            {LINKS.filter((l) => !l.kpi || profile.can_view_kpi).map((link) => (
              <Link
                key={link.href}
                href={link.href}
                className={pathname.startsWith(link.href) ? "active" : ""}
              >
                {link.label}
              </Link>
            ))}
          </nav>
        )}
        {profile && (
          <span className="row">
            <span className="muted">{profile.name}</span>
            <button className="secondary" onClick={() => void signOut()}>
              Đăng xuất
            </button>
          </span>
        )}
      </header>
      <main>
        <p className="notice">
          Bạn đang dùng trợ lý AI. Nội dung AI tổng hợp chỉ là khuyến nghị kèm căn cứ; quyết định
          thuộc người có thẩm quyền.
        </p>
        {error && <p className="error">{error}</p>}
        {!ready && <p className="muted">Đang tải…</p>}
        {signedOut &&
          (authMode === "dev" ? (
            <DevLogin />
          ) : (
            <div className="card">
              <p>Vui lòng đăng nhập bằng tài khoản công ty (có mã xác thực OTP).</p>
              <button onClick={() => void signIn()}>Đăng nhập</button>
            </div>
          ))}
        {(profile || pathname === "/callback") && children}
      </main>
    </>
  );
}
