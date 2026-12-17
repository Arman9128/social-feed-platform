'use client';
import { useState, type FormEvent } from 'react';
import { api, json } from '@/lib/client';

export function AuthForm() {
  const [isNew, setIsNew] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const data = Object.fromEntries(new FormData(event.currentTarget));
      await api(isNew ? '/auth/register' : '/auth/login', json(data));
      location.href = '/feed'; // полная загрузка: скрипты перечитают cookie входа
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }

  return (
    // method="post": если отправить до загрузки скрипта, пароль не попадёт в адресную строку
    <form className="panel" method="post" onSubmit={submit}>
      <h1>{isNew ? 'Регистрация' : 'Вход'}</h1>
      {isNew && <label>Как вас зовут<input name="name" required maxLength={60} autoComplete="name" /></label>}
      <label>Имя пользователя
        <input name="username" required pattern="[a-z0-9_]{3,24}" autoComplete="username" autoCapitalize="none"
               title="От 3 до 24 символов: латинские строчные буквы, цифры, подчёркивание" />
      </label>
      <label>Пароль<input name="password" type="password" required minLength={4}
                          autoComplete={isNew ? 'new-password' : 'current-password'} /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="button" disabled={busy}>{isNew ? 'Зарегистрироваться' : 'Войти'}</button>
      <button type="button" className="link" onClick={() => { setIsNew(!isNew); setError(''); }}>
        {isNew ? 'У меня уже есть аккаунт' : 'Создать аккаунт'}
      </button>
      {!isNew && <p className="muted">Демо-доступ: demo / demo</p>}
    </form>
  );
}
