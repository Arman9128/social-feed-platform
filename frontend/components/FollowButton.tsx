'use client';
import { useEffect, useSyncExternalStore } from 'react';
import { useMe } from '@/lib/client';

const subscribe = (fn: () => void) => window.__follow.subscribe(fn);

/** Вся логика в lib/inline.ts. Здесь только разметка и чтение состояния. */
export function FollowButton({ kind, id, name }: { kind: 'authors' | 'categories'; id: number; name: string }) {
  const key = `${kind}/${id}`;
  const state = useSyncExternalStore(subscribe, () => window.__follow.get(key), () => 'unknown' as const);
  const error = useSyncExternalStore(subscribe, () => window.__follow.error(key), () => false);
  const me = useMe();
  useEffect(() => window.__follow.load([key]), [key]);

  if (kind === 'authors' && me?.id === id) return null;
  return (
    // suppressHydrationWarning: скрипт мог поменять data-state ещё до гидрации
    <form className="follow" data-follow={key} data-state={state} data-error={error}
          method="post" action={`/api/subscriptions/${key}`} suppressHydrationWarning>
      <button type="submit">
        <span className="off">Подписаться</span>
        <span className="on">Вы подписаны</span>
        <span className="sr-only">: {name}</span>
      </button>
      <span className="follow-error" role="status">Не получилось, попробуйте ещё раз</span>
    </form>
  );
}
