'use client';
import { useEffect, useState, type FormEvent } from 'react';
import { api, isLoggedIn } from '@/lib/client';
import type { Category } from '@/lib/types';
import { Icon } from './Icon';

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function Composer() {
  const [categories, setCategories] = useState<Category[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [previews, setPreviews] = useState<{ url: string; video: boolean }[]>([]);

  useEffect(() => {
    const next = files.map((f) => ({ url: URL.createObjectURL(f), video: f.type.startsWith('video/') }));
    setPreviews(next);
    return () => next.forEach((p) => URL.revokeObjectURL(p.url));
  }, [files]);

  useEffect(() => {
    if (!isLoggedIn()) location.replace('/login');
    api<Category[]>('/public/categories').then(setCategories, (e) => setError(e.message));
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (!files.length) data.delete('files'); // пустое поле браузер отправил бы как пустой файл
    if (!data.getAll('category_ids').length) return setError('Выберите хотя бы одну категорию');
    setError('');
    setStatus('Загружаем…');
    try {
      const post = await api<{ id: string; status: string }>(
        '/posts', { method: 'POST', body: data, signal: AbortSignal.timeout(120_000) });
      let state = post.status;
      for (let i = 0; state === 'processing' && i < 60; i++) {
        setStatus('Обрабатываем фото и видео…');
        await sleep(700);
        state = (await api<{ status: string }>(`/posts/${post.id}/status`)).status;
      }
      if (state === 'failed') throw new Error('Не удалось обработать файл. Попробуйте другой');
      if (state === 'processing') throw new Error('Обработка идёт дольше обычного. Пост появится в профиле сам');
      location.href = `/post/${post.id}`;
    } catch (e) { setError((e as Error).message); setStatus(''); }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h1>Новый пост</h1>
      <label className="drop">
        {previews.length > 0
          ? <span className="previews">{previews.map((p) => p.video
            ? <video key={p.url} src={p.url} muted playsInline /> : <img key={p.url} src={p.url} alt="" />)}</span>
          : <><Icon name="image" /><span>Добавьте фото или видео</span></>}
        <small>{previews.length ? 'Нажмите, чтобы выбрать другие' : 'До 4 файлов, всего до 50 МБ'}</small>
        <input type="file" name="files" multiple accept="image/jpeg,image/png,image/webp,image/gif,image/avif,video/mp4,video/webm"
               onChange={(e) => setFiles([...(e.target.files ?? [])])} />
      </label>
      <label>Подпись<textarea name="body" rows={4} maxLength={5000} placeholder="Расскажите, что на кадре" /></label>
      <fieldset>
        <legend>Категории</legend>
        {categories.map((c) => (
          <label key={c.id} className="check"><input type="checkbox" name="category_ids" value={c.id} /><span>{c.name}</span></label>
        ))}
      </fieldset>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="button" disabled={!!status}>{status || 'Опубликовать'}</button>
    </form>
  );
}
