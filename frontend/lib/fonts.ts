import localFont from 'next/font/local';

// Один вариативный шрифт на весь интерфейс: 41 КБ на кириллицу и латиницу вместе.
export const cyrillic = localFont({
  src: '../fonts/geologica-cyrillic.woff2', variable: '--font-cyrillic', weight: '100 900', display: 'swap',
  adjustFontFallback: false,
  declarations: [{ prop: 'unicode-range', value: 'U+0301, U+0400-045F, U+0490-0491, U+04B0-04B1, U+2116' }],
});
export const latin = localFont({
  src: '../fonts/geologica-latin.woff2', variable: '--font-latin', weight: '100 900', display: 'swap',
});
