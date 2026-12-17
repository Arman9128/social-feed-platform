'use client';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, isLoggedIn, json, useMe } from '@/lib/client';
import type { Comment, Comments } from '@/lib/types';
import { Avatar, Time } from './PostCard';

export function CommentList({ postId, initial }: { postId: string; initial: Comments }) {
  const [data, setData] = useState(initial);
  const [own, setOwn] = useState<Comment[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const attempt = useRef<string | null>(null);
  const me = useMe();

  const refresh = useCallback(async () => {
    setLoading(true);
    // Гости читают из кэша Nginx, вошедшие мимо него, чтобы сразу видеть свои комментарии
    const scope = isLoggedIn() ? '' : '/public';
    const fresh = await api<Comments>(`${scope}/posts/${postId}/comments`).catch(() => null);
    if (fresh && fresh.status !== 'unavailable') setData(fresh);
    setLoading(false);
  }, [postId]);

  // Страница могла попасть в кэш Nginx без комментариев. Тогда дозагружаем их сами.
  useEffect(() => {
    if (initial.status !== 'fresh' || isLoggedIn()) refresh();
  }, [initial.status, refresh]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const body = String(new FormData(form).get('body')).trim();
    if (!body || sending) return;
    // Ключ один на все повторы этого комментария: сервис не создаст дубль
    attempt.current ??= newId();
    setSending(true);
    setError('');
    try {
      const created = await api<Comment>(
        `/posts/${postId}/comments`, json({ body, idempotency_key: attempt.current }));
      setOwn((old) => [created, ...old]);
      attempt.current = null;
      form.reset();
    } catch (e) { setError((e as Error).message); } finally { setSending(false); }
  }

  const known = new Set(data.items.map((c) => c.id));
  const extra = own.filter((c) => !known.has(c.id));
  const items = [...extra, ...data.items];
  return (
    <section className="comments">
      <h2>Комментарии{data.status !== 'unavailable' && <span> {data.total + extra.length}</span>}</h2>
      {me && (
        <form onSubmit={submit} className="comment-form">
          <label className="sr-only" htmlFor="comment">Ваш комментарий</label>
          <textarea id="comment" name="body" rows={2} maxLength={1000} required placeholder="Ваш комментарий"
                    onChange={() => { attempt.current = null; }} />
          <button className="button" disabled={sending}>{sending ? 'Отправляем…' : 'Отправить'}</button>
          {error && <p className="error" role="alert">{error}</p>}
        </form>
      )}
      {me === null && <p className="muted"><Link href="/login">Войдите</Link>, чтобы оставить комментарий.</p>}
      {data.status === 'unavailable' && (
        <p className="notice">Комментарии временно недоступны.{' '}
          <button className="link" onClick={refresh} disabled={loading}>{loading ? 'Загружаем…' : 'Повторить'}</button>
        </p>
      )}
      {data.status !== 'unavailable' && !items.length && <p className="muted">Комментариев пока нет.</p>}
      <ul>
        {items.map((c) => (
          <li key={c.id}>
            <Avatar author={{ id: hue(c.author_name), name: c.author_name }} />
            <div>
              <strong>{c.author_name}</strong> <small><Time value={c.created_at} /></small>
              <p>{c.body}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

const hue = (name: string) => [...name].reduce((sum, char) => sum + char.charCodeAt(0), 0);

/** crypto.randomUUID есть только на https и localhost, а стенд могут открыть по IP */
function newId() {
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64;
  b[8] = (b[8] & 63) | 128;
  const hex = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})/, '$1-$2-$3-$4-');
}
