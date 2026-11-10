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

// Roles known to the default configuration; any other role can still be typed by hand.
const DEV_ROLES: { code: string; label: string }[] = [
  { code: "truc_ca", label: "Trực ca" },
  { code: "ky_thuat", label: "Kỹ thuật" },
  { code: "hanh_chinh", label: "Hành chính" },
  { code: "lanh_dao", label: "Lãnh đạo" },
  { code: "quan_tri_tai_lieu", label: "Quản trị tài liệu" },
  { code: "phe_duyet_tai_lieu", label: "Phê duyệt tài liệu" },
  { code: "nhap_so_lieu", label: "Nhập số liệu" },
  { code: "can_bo_tchc", label: "Cán bộ TCHC (xử lý phiếu)" },
  { code: "quan_tri_he_thong", label: "Quản trị hệ thống" },
];

const DEV_PRESETS: { label: string; user: string; roles: string; employee: string }[] = [
  { label: "Nhân viên", user: "nv1", roles: "truc_ca,ky_thuat,hanh_chinh", employee: "NV001" },
  { label: "Quản trị tài liệu", user: "qt1", roles: "ky_thuat,quan_tri_tai_lieu", employee: "NV010" },
  { label: "Người duyệt", user: "pd1", roles: "ky_thuat,phe_duyet_tai_lieu", employee: "NV011" },
  { label: "Lãnh đạo", user: "ld1", roles: "lanh_dao,hanh_chinh", employee: "NV020" },
  { label: "Cán bộ TCHC", user: "tc1", roles: "hanh_chinh,can_bo_tchc", employee: "NV030" },
];

function splitRoles(text: string): string[] {
  return text
    .split(",")
    .map((r) => r.trim())
    .filter((r) => r.length > 0);
}

function DevLogin() {
  const { signIn } = useAuth();
  const [user, setUser] = useState("nv1");
  const [roles, setRoles] = useState("truc_ca,ky_thuat,hanh_chinh");
  const [employee, setEmployee] = useState("NV001");
  const selected = splitRoles(roles);

  function toggle(code: string) {
    const next = selected.includes(code) ? selected.filter((r) => r !== code) : [...selected, code];
    setRoles(next.join(","));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void signIn({ user, roles: splitRoles(roles).join(","), employee });
  }

  return (
    <form className="card" onSubmit={submit} style={{ maxWidth: 560 }}>
      <h2>Đăng nhập (chế độ phát triển)</h2>
      <div className="row" style={{ marginBottom: 12 }}>
        <span className="muted">Chọn nhanh:</span>
        {DEV_PRESETS.map((p) => (
          <button
            key={p.label}
            type="button"
            className="secondary"
            onClick={() => {
              setUser(p.user);
              setRoles(p.roles);
              setEmployee(p.employee);
            }}
          >
            {p.label}
          </button>
        ))}
      </div>
      <label>
        Mã người dùng
        <input value={user} onChange={(e) => setUser(e.target.value)} required />
      </label>
      <label>
        Vai trò (tick để chọn, hoặc tự nhập, phân cách bằng dấu phẩy)
        <input value={roles} onChange={(e) => setRoles(e.target.value)} />
      </label>
      <div className="role-picks">
        {DEV_ROLES.map((r) => (
          <label key={r.code} className="role-pick">
            <input
              type="checkbox"
              checked={selected.includes(r.code)}
              onChange={() => toggle(r.code)}
            />
            {r.label} <span className="muted">({r.code})</span>
          </label>
        ))}
      </div>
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
