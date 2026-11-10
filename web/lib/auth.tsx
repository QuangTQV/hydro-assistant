"use client";

// Sign-in: Keycloak (OIDC authorization code + PKCE, MFA enforced by the realm and re-checked by
// the API) or, against a development backend only, a header-based dev login.

import { UserManager, WebStorageStateStore } from "oidc-client-ts";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import type { Profile } from "@/lib/types";

export type DevIdentity = { user: string; roles: string; employee: string };

type AuthState = {
  profile: Profile | null;
  ready: boolean;
  error: string;
  headers: () => Promise<Record<string, string>>;
  signIn: (dev?: DevIdentity) => Promise<void>;
  signOut: () => Promise<void>;
  reauthenticate: () => Promise<void>;
  refreshProfile: () => Promise<void>;
};

const mode = process.env.NEXT_PUBLIC_AUTH_MODE === "dev" ? "dev" : "oidc";
const DEV_KEY = "hydro.dev-identity";
const AuthContext = createContext<AuthState | null>(null);

let manager: UserManager | null = null;
export function userManager(): UserManager {
  if (manager === null) {
    manager = new UserManager({
      authority: process.env.NEXT_PUBLIC_OIDC_AUTHORITY ?? "",
      client_id: process.env.NEXT_PUBLIC_OIDC_CLIENT_ID ?? "hydro-web",
      redirect_uri: `${window.location.origin}/callback`,
      post_logout_redirect_uri: window.location.origin,
      response_type: "code",
      scope: "openid",
      automaticSilentRenew: true,
      // Tokens live in this tab's session storage only.
      userStore: new WebStorageStateStore({ store: window.sessionStorage }),
    });
  }
  return manager;
}

function readDevIdentity(): DevIdentity | null {
  try {
    const raw = window.sessionStorage.getItem(DEV_KEY);
    return raw ? (JSON.parse(raw) as DevIdentity) : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");

  const headers = useCallback(async (): Promise<Record<string, string>> => {
    if (mode === "dev") {
      const identity = readDevIdentity();
      if (!identity) return {};
      return {
        "X-Dev-User": identity.user,
        "X-Dev-Roles": identity.roles,
        ...(identity.employee ? { "X-Dev-Employee": identity.employee } : {}),
      };
    }
    const user = await userManager().getUser();
    return user && !user.expired ? { Authorization: `Bearer ${user.access_token}` } : {};
  }, []);

  const refreshProfile = useCallback(async () => {
    const auth = await headers();
    if (Object.keys(auth).length === 0) {
      setProfile(null);
      setReady(true);
      return;
    }
    const response = await fetch("/api/me", { headers: auth });
    if (response.ok) {
      setProfile((await response.json()) as Profile);
      setError("");
    } else if (response.status === 401 && mode === "oidc") {
      // Token without OTP (e.g. the session that just set up OTP): sign in again with OTP.
      await userManager().signinRedirect({ prompt: "login" });
      return;
    } else {
      setProfile(null);
      setError("Không đăng nhập được, vui lòng thử lại.");
    }
    setReady(true);
  }, [headers]);

  useEffect(() => {
    void refreshProfile();
  }, [refreshProfile]);

  const signIn = useCallback(
    async (dev?: DevIdentity) => {
      if (mode === "dev") {
        if (dev) window.sessionStorage.setItem(DEV_KEY, JSON.stringify(dev));
        await refreshProfile();
        return;
      }
      await userManager().signinRedirect();
    },
    [refreshProfile],
  );

  const signOut = useCallback(async () => {
    setProfile(null);
    if (mode === "dev") {
      window.sessionStorage.removeItem(DEV_KEY);
      return;
    }
    await userManager().signoutRedirect();
  }, []);

  const reauthenticate = useCallback(async () => {
    if (mode === "oidc") await userManager().signinRedirect({ prompt: "login" });
  }, []);

  const value = useMemo(
    () => ({ profile, ready, error, headers, signIn, signOut, reauthenticate, refreshProfile }),
    [profile, ready, error, headers, signIn, signOut, reauthenticate, refreshProfile],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const value = useContext(AuthContext);
  if (value === null) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}

export const authMode = mode;
