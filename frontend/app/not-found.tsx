import Link from 'next/link';

export default function NotFound() {
  return (
    <div className="empty">
      <h1>Здесь ничего нет</h1>
      <p>Страницу удалили, или в адресе ошибка.</p>
      <Link href="/" className="button">На главную</Link>
    </div>
  );
}
