import type { Media as MediaItem } from '@/lib/types';
import { Video } from './Video';

type Image = Extract<MediaItem, { kind: 'image' }>;

/** Размер выбирает браузер: только он точно знает ширину и плотность экрана */
export function Picture({ image, alt, sizes, eager }: { image: Image; alt: string; sizes: string; eager?: boolean }) {
  const srcSet = (type: string) => image.widths.map((w) => `${image.base}/w${w}.${type} ${w}w`).join(', ');
  return (
    <picture>
      <source type="image/avif" srcSet={srcSet('avif')} sizes={sizes} />
      <img src={`${image.base}/w${image.widths.at(-1)}.jpg`} srcSet={srcSet('jpg')} sizes={sizes}
           width={image.width} height={image.height} alt={alt} decoding="async"
           loading={eager ? 'eager' : 'lazy'} fetchPriority={eager ? 'high' : 'auto'} />
    </picture>
  );
}

export function Media({ items, alt, priority, sizes = '(min-width: 680px) 620px, 100vw' }: {
  items: MediaItem[]; alt: string; priority?: boolean; sizes?: string;
}) {
  if (!items.length) return null;
  return (
    <div className="media" data-count={items.length}>
      {items.map((item, index) => item.kind === 'video'
        ? <Video key={item.base} src={`${item.base}/${item.file}`} />
        : <Picture key={item.base} image={item} alt={alt} sizes={sizes} eager={priority && index === 0} />)}
    </div>
  );
}
