import type { Page } from '@/lib/types';
import { MorePosts } from './MorePosts';
import { Tile } from './Tile';

/** Мозаика постов автора или категории с догрузкой */
export function Gallery({ posts, path }: { posts: Page; path: string }) {
  if (!posts.items.length) {
    return <div className="empty"><h2>Постов пока нет</h2><p>Подпишитесь, чтобы не пропустить первый.</p></div>;
  }
  return (
    <>
      <div className="mosaic" data-feature={posts.items.length >= 6 || undefined}>
        {posts.items.map((post, i) => <Tile key={post.id} post={post} priority={i === 0} />)}
      </div>
      <MorePosts path={path} cursor={posts.next_cursor} />
    </>
  );
}
