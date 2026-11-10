"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth, userManager } from "@/lib/auth";

export default function Callback() {
  const router = useRouter();
  const { refreshProfile } = useAuth();
  const [error, setError] = useState("");

  useEffect(() => {
    userManager()
      .signinRedirectCallback()
      .then(async () => {
        await refreshProfile();
        router.replace("/chat");
      })
      .catch(() => setError("Đăng nhập không thành công. Vui lòng thử lại."));
  }, [refreshProfile, router]);

  return <p className={error ? "error" : "muted"}>{error || "Đang đăng nhập…"}</p>;
}
