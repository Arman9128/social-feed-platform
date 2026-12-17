'use client';
import { useEffect, useRef } from 'react';
import { useTier } from '@/lib/client';

/** На слабых устройствах видео запускается только по нажатию, на остальных играет в зоне видимости. */
export function Video({ src }: { src: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  const tier = useTier();

  useEffect(() => {
    const video = ref.current;
    if (!video || tier === 'low' || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) video.play().catch(() => {});
      else video.pause();
    }, { threshold: 0.6 });
    observer.observe(video);
    return () => observer.disconnect();
  }, [tier]);

  return <video ref={ref} src={src} controls muted loop playsInline preload={tier === 'high' ? 'auto' : 'metadata'} />;
}
