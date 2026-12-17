import type { Metadata } from 'next';
import { Composer } from '@/components/Composer';

export const metadata: Metadata = { title: 'Новый пост' };
export default function NewPostPage() { return <div className="column narrow"><Composer /></div>; }
