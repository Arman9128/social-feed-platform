import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { FollowButton } from '@/components/FollowButton';
import { Gallery } from '@/components/Gallery';
import { Avatar } from '@/components/PostCard';
import { getProfile } from '@/lib/server';
import { followers } from '@/lib/text';

export const dynamic = 'force-dynamic';
type Props = { params: Promise<{ username: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: (await getProfile((await params).username))?.name };
}

export default async function ProfilePage({ params }: Props) {
  const profile = await getProfile((await params).username);
  if (!profile) notFound();
  return (
    <>
      <div className="sky" aria-hidden />
      <div className="page-head">
        <Avatar author={profile} large />
        <div>
          <h1>{profile.name}</h1>
          <p>@{profile.username} · {followers(profile.followers_count)}</p>
        </div>
        <FollowButton kind="authors" id={profile.id} name={profile.name} />
      </div>
      <Gallery posts={profile.posts} path={`/public/users/${profile.username}/posts`} />
    </>
  );
}
