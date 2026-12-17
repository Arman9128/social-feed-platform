import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';
import { Header } from '@/components/Header';
import { cyrillic, latin } from '@/lib/fonts';
import { followScript, tierScript } from '@/lib/inline';
import './globals.css';

export const metadata: Metadata = {
  title: { default: 'Скай', template: '%s · Скай' },
  description: 'Фото и видео от авторов, на которых вы подписаны',
};
export const viewport: Viewport = { width: 'device-width', initialScale: 1, viewportFit: 'cover' };

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="ru" className={`${cyrillic.variable} ${latin.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: tierScript }} />
        <script dangerouslySetInnerHTML={{ __html: followScript }} />
      </head>
      <body>
        <Header />
        <main>{children}</main>
      </body>
    </html>
  );
}
