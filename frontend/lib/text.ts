const rules = new Intl.PluralRules('ru');
const words: Record<string, string> = { one: 'подписчик', few: 'подписчика' };

export const followers = (count?: number | null) =>
  count == null ? '' : `${count.toLocaleString('ru-RU')} ${words[rules.select(count)] ?? 'подписчиков'}`;
