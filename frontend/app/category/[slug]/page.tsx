import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { FollowButton } from '@/components/FollowButton';
import { Gallery } from '@/components/Gallery';
import { getCategory } from '@/lib/server';

export const dynamic = 'force-dynamic';
type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: (await getCategory((await params).slug))?.name };
}

export default async function CategoryPage({ params }: Props) {
  const category = await getCategory((await params).slug);
  if (!category) notFound();
  return (
    <>
      <div className="sky" aria-hidden />
      <div className="page-head">
        <h1>{category.name}</h1>
        <FollowButton kind="categories" id={category.id} name={category.name} />
      </div>
      <Gallery posts={category.posts} path={`/public/categories/${category.slug}/posts`} />
    </>
  );
}
