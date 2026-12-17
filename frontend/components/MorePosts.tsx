'use client';
import { useState } from 'react';
import { api } from '@/lib/client';
import type { Page, Post } from '@/lib/types';
import { Tile } from './Tile';

export function MorePosts({ path, cursor: first }: { path: string; cursor: string | null }) {
  const [posts, setPosts] = useState<Post[]>([]);
  const [cursor, setCursor] = useState(first);
  const [status, setStatus] = useState<'idle' | 'loading' | 'error'>('idle');

  async function load() {
    setStatus('loading');
    try {
      const page = await api<Page>(`${path}?cursor=${cursor}`);
      setPosts((old) => [...old, ...page.items]);
      setCursor(page.next_cursor);
      setStatus('idle');
    } catch { setStatus('error'); }
  }

  return (
    <>
      {posts.length > 0 && <div className="mosaic more-posts">{posts.map((post) => <Tile key={post.id} post={post} />)}</div>}
      {cursor && (
        <button className="button quiet show-more" onClick={load} disabled={status === 'loading'}>
          {status === 'loading' ? 'Загружаем…' : status === 'error' ? 'Не загрузилось. Повторить' : 'Показать ещё'}
        </button>
      )}
    </>
  );
}
