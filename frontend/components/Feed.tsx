'use client';
import { useWindowVirtualizer } from '@tanstack/react-virtual';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError, useTier } from '@/lib/client';
import type { Page, Post } from '@/lib/types';
import { PostCard } from './PostCard';

type FeedPage = Page & { has_subscriptions: boolean };
const OVERSCAN = { low: 1, base: 3, high: 6 };

export function Feed() {
  const [posts, setPosts] = useState<Post[]>([]);
  const [cursor, setCursor] = useState<string | null>('');
  const [subscribed, setSubscribed] = useState(true);
  const [error, setError] = useState('');
  const busy = useRef(false);
  const tier = useTier();

  const load = useCallback(async (from: string) => {
    if (busy.current) return;
    busy.current = true;
    setError('');
    try {
      const page = await api<FeedPage>(`/feed?cursor=${from}`);
      setPosts((old) => (from ? [...old, ...page.items] : page.items));
      setCursor(page.next_cursor);
      setSubscribed(page.has_subscriptions);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) location.replace('/login');
      else setError((e as Error).message);
    } finally { busy.current = false; }
  }, []);
  useEffect(() => { load(''); }, [load]);

  // В DOM живут только видимые карточки: длинная лента не съедает память слабого телефона
  const list = useWindowVirtualizer({
    count: posts.length, estimateSize: () => 860, overscan: OVERSCAN[tier], gap: 56,
    getItemKey: (index) => posts[index].id,
  });
  const rows = list.getVirtualItems();
  const last = rows.at(-1)?.index ?? -1;
  useEffect(() => {
    if (cursor && !error && last >= posts.length - 5) load(cursor);
  }, [last, posts.length, cursor, error, load]);

  if (!posts.length && cursor === null) {
    return (
      <div className="empty">
        <h2>{subscribed ? 'Пока нет новых постов' : 'Лента пуста'}</h2>
        <p>{subscribed ? 'Посты появятся здесь, как только их опубликуют.' : 'Подпишитесь на авторов или категории, и их посты появятся здесь.'}</p>
        <Link href="/" className="button">Найти, кого читать</Link>
      </div>
    );
  }
  return (
    <>
      <div style={{ height: list.getTotalSize(), position: 'relative' }}>
        {rows.map((row) => (
          <div key={row.key} ref={list.measureElement} data-index={row.index}
               style={{ position: 'absolute', top: 0, left: 0, width: '100%', transform: `translateY(${row.start}px)` }}>
            <PostCard post={posts[row.index]} priority={row.index === 0} />
          </div>
        ))}
      </div>
      {error ? <button className="button quiet show-more" onClick={() => load(cursor ?? '')}>{error}. Повторить</button>
        : <p className="feed-end">{cursor === null ? 'Это все посты' : 'Загружаем…'}</p>}
    </>
  );
}
