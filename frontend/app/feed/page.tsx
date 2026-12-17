import type { Metadata } from 'next';
import { Feed } from '@/components/Feed';

export const metadata: Metadata = { title: 'Моя лента' };
export default function FeedPage() {
  return <div className="column"><h1 className="title">Моя лента</h1><Feed /></div>;
}
