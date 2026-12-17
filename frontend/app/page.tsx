import Link from 'next/link';
import { FollowButton } from '@/components/FollowButton';
import { Avatar } from '@/components/PostCard';
import { Tile } from '@/components/Tile';
import { getHome } from '@/lib/server';
import { followers } from '@/lib/text';

export const dynamic = 'force-dynamic';

export default async function Home() {
  const home = await getHome();
  if (!home) throw new Error('API /home: 404');
  return (
    <>
      <div className="sky tall" aria-hidden />
      <section className="hero">
        <h1>Кадры от&nbsp;тех, за&nbsp;кем хочется следить</h1>
        <nav className="chips" aria-label="Категории">
          {home.categories.map((c) => (
            <Link key={c.id} href={`/category/${c.slug}`} prefetch={false} className="chip">{c.name}</Link>
          ))}
        </nav>
      </section>
      <section aria-label="Свежие посты" className="mosaic" data-feature>
        {home.posts.map((post, i) => <Tile key={post.id} post={post} priority={i === 0} />)}
      </section>
      <section className="people">
        <h2>Кого читать</h2>
        <ul>
          {home.authors.map((a) => (
            <li key={a.id}>
              <Link href={`/profile/${a.username}`} prefetch={false}>
                <Avatar author={a} large />
                <strong>{a.name}</strong>
                <small>{followers(a.followers_count)}</small>
              </Link>
              <FollowButton kind="authors" id={a.id} name={a.name} />
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
