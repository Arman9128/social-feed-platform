'use client';
import { useEffect, useState, useSyncExternalStore } from 'react';
import type { Author } from './types';

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { signal: AbortSignal.timeout(15_000), ...init });
  } catch {
    throw new ApiError(0, 'Нет связи с сервером. Попробуйте ещё раз');
  }
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new ApiError(response.status, typeof detail === 'string' ? detail : 'Проверьте введённые данные');
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const json = (body: unknown): RequestInit => ({
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});

export const isLoggedIn = () => document.cookie.includes('logged_in=1');

let mePromise: Promise<Author | null> | undefined;

/** undefined: ещё не знаем, null: гость */
export function useMe() {
  const [me, setMe] = useState<Author | null | undefined>(undefined);
  useEffect(() => {
    mePromise ??= isLoggedIn() ? api<Author>('/me').catch(() => null) : Promise.resolve(null);
    mePromise.then(setMe);
  }, []);
  return me;
}

export type Tier = 'low' | 'base' | 'high';
const noSubscription = () => () => {};

/** Во время гидрации всегда base, как на сервере: иначе разметка разошлась бы */
export const useTier = () =>
  useSyncExternalStore<Tier>(
    noSubscription,
    () => (document.documentElement.dataset.tier as Tier) ?? 'base',
    () => 'base',
  );
