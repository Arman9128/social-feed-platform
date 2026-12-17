import type { NextConfig } from 'next';

const config: NextConfig = {
  output: 'standalone',
  turbopack: { root: __dirname },
  poweredByHeader: false,
  // Метаданные не стримим: HTTP-статус должен быть известен до первого байта,
  // иначе Nginx сохранит 200 для несуществующего поста
  htmlLimitedBots: /.*/,
};

export default config;
