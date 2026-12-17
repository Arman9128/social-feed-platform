'use client';
import { useState } from 'react';
import { api, useMe } from '@/lib/client';
import type { Post } from '@/lib/types';

export function DeletePost({ post }: { post: Post }) {
  const me = useMe();
  const [error, setError] = useState('');
  if (me?.id !== post.author.id) return null;
  async function remove() {
    if (!confirm('Удалить пост? Вернуть его не получится.')) return;
    try {
      await api(`/posts/${post.id}`, { method: 'DELETE' });
      location.href = `/profile/${post.author.username}`;
    } catch (e) { setError((e as Error).message); }
  }
  return <p className="delete"><button className="danger" onClick={remove}>Удалить пост</button>{error && <span className="error"> {error}</span>}</p>;
}
