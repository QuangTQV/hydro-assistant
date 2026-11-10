"use client";

// Typed calls to the backend with the signed-in user's credentials.

import { useCallback } from "react";

import { useAuth } from "@/lib/auth";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly problems: string[] = [],
  ) {
    super(message);
  }
}

type Detail = string | { message?: string; problems?: string[]; code?: string } | undefined;

async function failure(response: Response): Promise<ApiError> {
  let detail: Detail;
  try {
    detail = ((await response.json()) as { detail?: Detail }).detail;
  } catch {
    detail = undefined;
  }
  if (typeof detail === "string") return new ApiError(response.status, detail);
  if (detail && typeof detail === "object") {
    return new ApiError(response.status, detail.message ?? "Có lỗi xảy ra", detail.problems ?? []);
  }
  return new ApiError(response.status, `Có lỗi xảy ra (${response.status})`);
}

export function useApi() {
  const { headers, reauthenticate } = useAuth();

  const request = useCallback(
    async (path: string, init: RequestInit = {}): Promise<Response> => {
      const response = await fetch(path, {
        ...init,
        headers: { ...(init.headers ?? {}), ...(await headers()) },
      });
      if (response.status === 401) await reauthenticate();
      if (!response.ok) throw await failure(response);
      return response;
    },
    [headers, reauthenticate],
  );

  const get = useCallback(
    async <T,>(path: string): Promise<T> => (await (await request(path)).json()) as T,
    [request],
  );

  const post = useCallback(
    async <T,>(path: string, body?: unknown): Promise<T> => {
      const response = await request(path, {
        method: "POST",
        headers: body === undefined ? {} : { "Content-Type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
    },
    [request],
  );

  const upload = useCallback(
    async <T,>(path: string, form: FormData): Promise<T> =>
      (await (await request(path, { method: "POST", body: form })).json()) as T,
    [request],
  );

  /** An authenticated binary download (page image, export) as an object URL. */
  const blobUrl = useCallback(
    async (path: string): Promise<string> => URL.createObjectURL(await (await request(path)).blob()),
    [request],
  );

  return { get, post, upload, blobUrl };
}
