import 'server-only';
import { cache } from 'react';
import type { Author, Category, Comments, Page, Post } from './types';

const API = `${process.env.API_URL ?? 'http://localhost:8000'}/api/public`;

// Общий дедлайн данных на один рендер. Он меньше proxy_read_timeout в Nginx (2 с).
const pageDeadline = cache(() => AbortSignal.timeout(1200));

// После ошибки Next.js рендерит страницу ошибки и снова вызывает generateMetadata, то есть ждёт
// тот же таймаут второй раз. Поэтому секунду помним, что путь не ответил, и сдаёмся сразу.
const failed = new Map<string, unknown>();

/** null означает «не найдено», всё остальное плохое бросает ошибку, и Nginx отдаёт старую копию */
async function get<T>(path: string, ms: number): Promise<T | null> {
  if (failed.has(path)) throw failed.get(path);
  try {
    return await request<T>(path, ms);
  } catch (error) {
    failed.set(path, error);
    setTimeout(() => failed.delete(path), 1000);
    throw error;
  }
}

async function request<T>(path: string, ms: number): Promise<T | null> {
  const response = await fetch(API + path, {
    cache: 'no-store', // кэшем владеет Nginx, второй слой только запутал бы сроки жизни
    signal: AbortSignal.any([pageDeadline(), AbortSignal.timeout(ms)]),
  });
  if (response.status === 404 || response.status === 422) return null;
  if (!response.ok) throw new Error(`API ${path}: ${response.status}`);
  return response.json();
}

// cache(): generateMetadata и страница делят один запрос
export const getPost = cache((id: string) => get<Post>(`/posts/${encodeURIComponent(id)}`, 1000));

export const getComments = (id: string): Promise<Comments> =>
  get<Comments>(`/posts/${encodeURIComponent(id)}/comments`, 700)
    .catch(() => null)
    .then((data) => data ?? { status: 'unavailable', items: [], total: 0 });

export const getProfile = cache((username: string) =>
  get<Author & { posts: Page }>(`/users/${encodeURIComponent(username)}`, 1000));

export const getCategory = cache((slug: string) =>
  get<Category & { posts: Page }>(`/categories/${encodeURIComponent(slug)}`, 1000));

export const getHome = () =>
  get<{ posts: Post[]; authors: Author[]; categories: Category[] }>('/home', 1000);
