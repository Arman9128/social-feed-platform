export type Author = { id: number; username: string; name: string; followers_count?: number | null };
export type Category = { id: number; slug: string; name: string; followers_count?: number };
export type Media =
  | { kind: 'image'; base: string; width: number; height: number; widths: number[] }
  | { kind: 'video'; base: string; file: string };
export type Post = {
  id: string; body: string; media: Media[]; categories: Category[]; published_at: string; author: Author;
};
export type Page = { items: Post[]; next_cursor: string | null };
export type Comment = { id: string; author_name: string; body: string; created_at: string };
export type Comments = { status: 'fresh' | 'stale' | 'unavailable'; items: Comment[]; total: number };
