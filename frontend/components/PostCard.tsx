import Link from 'next/link';
import type { Author, Post } from '@/lib/types';
import { Icon } from './Icon';
import { Media } from './Media';

const dateFormat = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow',
});

export const Time = ({ value }: { value: string }) => (
  <time dateTime={value} suppressHydrationWarning>{dateFormat.format(new Date(value))}</time>
);

export const Avatar = ({ author, large }: { author: Pick<Author, 'id' | 'name'>; large?: boolean }) => (
  <span className={large ? 'avatar large' : 'avatar'} data-hue={author.id % 6} aria-hidden>{author.name[0]}</span>
);

export const Byline = ({ post }: { post: Post }) => (
  <Link href={`/profile/${post.author.username}`} prefetch={false} className="author">
    <Avatar author={post.author} />
    <span><strong>{post.author.name}</strong><small><Time value={post.published_at} /></small></span>
  </Link>
);

export const Chips = ({ post }: { post: Post }) => post.categories.map((c) => (
  <Link key={c.id} href={`/category/${c.slug}`} prefetch={false} className="chip">{c.name}</Link>
));

/** Пост в ленте: фото во всю ширину, подпись под ним */
export function PostCard({ post, priority }: { post: Post; priority?: boolean }) {
  return (
    <article className="card" data-kind={post.media.length ? 'photo' : 'text'}>
      <header><Byline post={post} /></header>
      <Media items={post.media} alt={`Фото: ${post.author.name}`} priority={priority} />
      {post.body && <p className="card-body">{post.body}</p>}
      <footer>
        <Chips post={post} />
        <Link href={`/post/${post.id}`} prefetch={false} className="more"><Icon name="comment" />Обсудить</Link>
      </footer>
    </article>
  );
}
