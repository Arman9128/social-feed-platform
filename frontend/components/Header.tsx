'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { api, useMe } from '@/lib/client';
import { Icon } from './Icon';

async function logout() {
  await api('/auth/logout', { method: 'POST' }).catch(() => {});
  location.href = '/';
}

export function Header() {
  const me = useMe();
  const path = usePathname();
  const current = (href: string) => (path === href ? 'page' as const : undefined);
  return (
    <>
      <header className="top">
        <Link href="/" prefetch={false} className="logo" aria-label="Скай, на главную">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2.2 10.500a10 10 0 0 1 19.600 0ZM2 13h20a10 10 0 0 1-.7 2.700H2.700A10 10 0 0 1 2 13ZM4.200 18h15.600a10 10 0 0 1-15.600 0Z" /></svg>
          Скай
        </Link>
        {/* HTML общий для всех, поэтому личная часть меню появляется на клиенте */}
        {me && (
          <nav aria-label="Основное меню">
            <Link className="wide-only" href="/feed" prefetch={false} aria-current={current('/feed')}>Моя лента</Link>
            <Link className="wide-only" href={`/profile/${me.username}`} prefetch={false}
                  aria-current={current(`/profile/${me.username}`)}>{me.name}</Link>
            <button onClick={logout}>Выйти</button>
            <Link className="wide-only new" href="/new" prefetch={false}><Icon name="add" />Новый пост</Link>
          </nav>
        )}
        {me === null && path !== '/login' && <nav><Link href="/login" prefetch={false} className="new">Войти</Link></nav>}
      </header>
      {me && (
        <nav className="tabs" aria-label="Разделы">
          {([['/feed', 'feed', 'Лента'], ['/', 'explore', 'Обзор'], ['/new', 'add', 'Пост'],
            [`/profile/${me.username}`, 'user', 'Профиль']] as const).map(([href, icon, text]) => (
            <Link key={href} href={href} prefetch={false} aria-current={current(href)}><Icon name={icon} />{text}</Link>
          ))}
        </nav>
      )}
    </>
  );
}
