import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { CommentList } from '@/components/CommentList';
import { DeletePost } from '@/components/DeletePost';
import { FollowButton } from '@/components/FollowButton';
import { Media } from '@/components/Media';
import { Byline, Chips } from '@/components/PostCard';
import { getComments, getPost } from '@/lib/server';

export const dynamic = 'force-dynamic';
type Props = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const post = await getPost((await params).id);
  return post ? { title: `${post.author.name}: ${post.body.slice(0, 60) || 'фото'}` } : {};
}

export default async function PostPage({ params }: Props) {
  const { id } = await params;
  // Параллельно. Ошибка поста роняет страницу, ошибка комментариев нет.
  const [post, comments] = await Promise.all([getPost(id), getComments(id)]);
  if (!post) notFound();
  return (
    <article className="post" data-kind={post.media.length ? 'photo' : 'text'}>
      <Media items={post.media} alt={`Фото: ${post.author.name}`} priority sizes="(min-width: 960px) 700px, 100vw" />
      <div className="post-side">
        <header>
          <Byline post={post} />
          <FollowButton kind="authors" id={post.author.id} name={post.author.name} />
        </header>
        {post.body && <p className="post-body">{post.body}</p>}
        <div className="chips"><Chips post={post} /></div>
        <DeletePost post={post} />
        <CommentList postId={id} initial={comments} />
      </div>
    </article>
  );
}
