// Скрипты, которые встраиваются в <head> и выполняются до загрузки React.

/** Класс устройства и время суток. Лёгкая версия по умолчанию, мощное устройство добавляет тяжёлое само. */
export const tierScript = String.raw`(() => {
  const n = navigator, c = n.connection;
  let slowBefore = false;
  try { slowBefore = Date.now() < +localStorage.getItem('slowUntil'); } catch {}
  const weak = n.deviceMemory <= 2 || (c && (c.saveData || /2g|3g/.test(c.effectiveType || '')));
  const root = document.documentElement;
  root.dataset.tier = slowBefore || weak ? 'low' : n.deviceMemory >= 8 ? 'high' : 'base';

  // Небо на странице соответствует времени у зрителя. Решает клиент: HTML в кэше один на всех
  const hour = new Date().getHours();
  root.dataset.sky = hour < 5 || hour >= 22 ? 'night' : hour < 10 ? 'dawn' : hour < 17 ? 'day' : 'dusk';

  // Характеристики говорят не всё. Если интерфейс реально тормозит (долгие задачи или медленный
  // отклик на нажатия), понижаем класс на неделю: телефон мог просто перегреться.
  let slow = 0;
  const watch = (options) => {
    try {
      new PerformanceObserver((list) => {
        slow += list.getEntries().filter((e) => e.duration > 200).length;
        if (slow < 5 || root.dataset.tier === 'low') return;
        root.dataset.tier = 'low';
        try { localStorage.setItem('slowUntil', Date.now() + 7 * 864e5); } catch {}
      }).observe(options);
    } catch {}
  };
  watch({ type: 'longtask', buffered: true });
  watch({ type: 'event', durationThreshold: 200, buffered: true });
})()`;

/**
 * Кнопки подписки. Скрипт единолично владеет состоянием и запросами, React только читает
 * window.__follow. Поэтому нажатие срабатывает до гидрации, а двойных запросов нет.
 */
export const followScript = String.raw`(() => {
  const items = new Map(), listeners = new Set(), wanted = new Set();
  const item = (key) => {
    if (!items.has(key)) {
      items.set(key, { state: 'unknown', error: false, confirmed: 'none', version: 0, loaded: false, queue: Promise.resolve() });
    }
    return items.get(key);
  };
  const set = (key, state, error) => {
    const it = item(key);
    it.state = state;
    it.error = !!error;
    document.querySelectorAll('form[data-follow="' + key + '"]').forEach((f) => {
      f.dataset.state = state;
      f.dataset.error = String(it.error);
    });
    listeners.forEach((fn) => fn());
  };
  const loggedIn = () => document.cookie.includes('logged_in=1');

  // Начальное состояние одним запросом на все кнопки. Гости бэкенд не трогают.
  const flush = async () => {
    const keys = [...wanted];
    wanted.clear();
    if (!keys.length) return;
    try {
      const r = await fetch('/api/subscriptions/state?keys=' + keys.join(','));
      if (!r.ok) throw r;
      const followed = await r.json();
      for (const key of keys) {
        const it = item(key);
        if (it.version) continue; // пользователь уже нажал, его выбор важнее
        it.confirmed = followed[key] ? 'following' : 'none';
        set(key, it.confirmed);
      }
    } catch {
      keys.forEach((key) => { item(key).loaded = false; });
    }
  };
  const load = (keys) => {
    if (!loggedIn()) return;
    const fresh = keys.filter((key) => !item(key).loaded);
    if (!fresh.length) return;
    if (!wanted.size) setTimeout(flush);
    fresh.forEach((key) => { item(key).loaded = true; wanted.add(key); });
  };

  document.addEventListener('submit', (e) => {
    const form = e.target.closest('form[data-follow]');
    if (!form) return;
    e.preventDefault();
    if (!loggedIn()) { location.href = '/login'; return; }
    const key = form.dataset.follow, it = item(key), version = ++it.version;
    const next = it.state === 'following' ? 'none' : 'following';
    set(key, next); // мгновенный отклик
    it.queue = it.queue.then(async () => { // запросы уходят строго по порядку
      if (version !== it.version) return; // есть более новое нажатие
      try {
        const r = await fetch('/api/subscriptions/' + key, {
          method: next === 'following' ? 'PUT' : 'DELETE',
          signal: AbortSignal.timeout(8000),
        });
        if (r.status === 401) { location.href = '/login'; return; }
        if (!r.ok) throw r;
        it.confirmed = next;
      } catch {
        if (version === it.version) set(key, it.confirmed, true); // откат к подтверждённому
      }
    });
  });
  document.addEventListener('DOMContentLoaded', () => {
    load([...new Set([...document.querySelectorAll('form[data-follow]')].map((f) => f.dataset.follow))]);
  });

  window.__follow = {
    get: (key) => item(key).state,
    error: (key) => item(key).error,
    load,
    subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
  };
})()`;

declare global {
  interface Window {
    __follow: {
      get(key: string): 'unknown' | 'none' | 'following';
      error(key: string): boolean;
      load(keys: string[]): void;
      subscribe(fn: () => void): () => void;
    };
  }
}
