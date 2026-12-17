import Link from 'next/link';
import type { Post } from '@/lib/types';
import { Icon } from './Icon';
import { Picture } from './Media';

/** Плитка мозаики. Пост без фото превращается в цитату. */
export function Tile({ post, priority }: { post: Post; priority?: boolean }) {
  const image = post.media.find((m) => m.kind === 'image');
  const video = post.media.find((m) => m.kind === 'video');
  const badge = video ? 'play' : post.media.length > 1 ? 'stack' : null;
  return (
    <article className="tile" data-kind={image || video ? 'photo' : 'text'} data-hue={post.author.id % 6}>
      <Link href={`/post/${post.id}`} prefetch={false}>
        {image ? <Picture image={image} alt="" sizes={priority ? '(min-width: 900px) 740px, 100vw' : '(min-width: 1140px) 365px, (min-width: 700px) 33vw, 50vw'} eager={priority} />
          : video && <video src={`${video.base}/${video.file}#t=0.1`} preload="metadata" muted playsInline tabIndex={-1} />}
        {badge && <span className="badge"><Icon name={badge} /></span>}
        <span className="tile-text">
          <span className="tile-body">{post.body || 'Без подписи'}</span>
          <span className="tile-author">{post.author.name}</span>
        </span>
      </Link>
    </article>
  );
}
