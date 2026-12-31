import { Injectable, inject, PLATFORM_ID } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, map, of, catchError, tap } from 'rxjs';
import { isPlatformBrowser } from '@angular/common';
import { ADMIN_KEY_STORAGE, API_BASE_URL } from './automation.service';

export interface Article {
  id: string;
  title: string;
  link: string;
  contentSnippet: string;
  isoDate: string;
  image: {
    small: string;
    large: string;
  };
  excerpt: string;
  category: string;
  categorySlug?: string;
  categoryColor?: string;
  date: string;
  author: string;
  sourceName?: string;
  sourceUrl?: string;
  readTime: number;
  tags: string[];
  sentiment?: string;
  sentimentScore?: number;
  keywords?: string[];
  viewCount?: number;
  isBookmarked?: boolean;
  aiSummary?: string;
  commentCount?: number;
}

export interface CommentItem {
  id: number;
  article_id: string;
  parent_id: number | null;
  author_name: string;
  body: string;
  created_at: string;
}

interface ApiResponse {
  messages: string;
  total: number;
  data: any[];
}

interface BackendArticlesResponse {
  total: number;
  items: Article[];
}

@Injectable({ providedIn: 'root' })
export class NewsService {
  private readonly http = inject(HttpClient);
  private readonly platformId = inject(PLATFORM_ID);
  private readonly CACHE_KEY = 'berita_kini_cache_v3';
  private readonly CACHE_EXPIRY = 180000; // 3 menit untuk fallback lokal

  private readonly categoryEndpointMap: Record<string, string> = {
    terbaru: '',
    nasional: 'nasional',
    internasional: 'internasional',
    ekonomi: 'ekonomi',
    olahraga: 'olahraga',
    hiburan: 'hiburan',
    teknologi: 'teknologi',
    politik: 'nasional',
    kesehatan: 'gaya-hidup',
    otomotif: 'ekonomi',
    'gaya-hidup': 'gaya-hidup',
    'gaya hidup': 'gaya-hidup',
  };

  private readonly urlCategoryMap: Record<string, string> = {
    nasional: 'Nasional',
    internasional: 'Internasional',
    ekonomi: 'Ekonomi',
    olahraga: 'Olahraga',
    hiburan: 'Hiburan',
    teknologi: 'Teknologi',
    'gaya-hidup': 'Gaya Hidup',
    otomotif: 'Otomotif',
    images: 'Foto',
    video: 'Video',
  };

  private isBrowser(): boolean {
    return isPlatformBrowser(this.platformId);
  }

  /** Mengambil berita terbaru dari SQLite backend Python, fallback ke API CNN publik bila offline. */
  getLatestNews(limit = 40): Observable<Article[]> {
    return this.getArticlesFromBackend({ sort: 'latest', limit }).pipe(
      map((items) => {
        if (items.length === 0) throw new Error('empty-backend');
        return items;
      }),
      catchError(() => this.fetchFromPublicApi('', 'terbaru'))
    );
  }

  /** Mengambil berita terpopuler berdasarkan view_count asli di SQLite. */
  getPopularNews(limit = 5): Observable<Article[]> {
    return this.getArticlesFromBackend({ sort: 'popular', limit }).pipe(
      map((items) => {
        if (items.length === 0) throw new Error('empty-backend');
        return items;
      }),
      catchError(() => this.getLatestNews(20).pipe(map((arr) => arr.slice(3, 3 + limit))))
    );
  }

  getNewsByCategory(category: string, limit = 40): Observable<Article[]> {
    const normalized = category.toLowerCase().trim();
    if (normalized === 'terbaru') {
      return this.getLatestNews(limit);
    }
    return this.getArticlesFromBackend({ category: normalized, sort: 'latest', limit }).pipe(
      map((items) => {
        if (items.length === 0) throw new Error('empty-category');
        return items;
      }),
      catchError(() => this.fetchCategoryFromPublicApi(normalized))
    );
  }

  searchNews(query: string): Observable<Article[]> {
    const q = (query || '').trim();
    if (q.length < 2) return of([]);
    return this.getArticlesFromBackend({ search: q, limit: 25 }).pipe(
      catchError(() =>
        this.getLatestNews().pipe(
          map((articles) =>
            articles.filter(
              (a) =>
                a.title.toLowerCase().includes(q.toLowerCase()) ||
                a.contentSnippet.toLowerCase().includes(q.toLowerCase()) ||
                a.category.toLowerCase().includes(q.toLowerCase())
            )
          )
        )
      )
    );
  }

  getArticleById(id: string, trackView = true): Observable<Article | undefined> {
    if (!this.isBrowser()) {
      return this.getLatestNews().pipe(map((list) => list.find((a) => a.id === id)));
    }
    return this.http.get<Article>(`${API_BASE_URL}/articles/${id}?track_view=${trackView}`).pipe(
      catchError(() =>
        this.findInFallbackCaches(id)
      )
    );
  }

  getComments(articleId: string): Observable<CommentItem[]> {
    return this.http.get<CommentItem[]>(`${API_BASE_URL}/articles/${articleId}/comments`).pipe(
      catchError(() => of([]))
    );
  }

  addComment(articleId: string, authorName: string, body: string, parentId: number | null = null): Observable<CommentItem> {
    return this.http.post<CommentItem>(`${API_BASE_URL}/articles/${articleId}/comments`, {
      authorName,
      body,
      parentId,
    });
  }

  private adminHeaders(): HttpHeaders {
    if (!this.isBrowser()) return new HttpHeaders();
    const key = sessionStorage.getItem(ADMIN_KEY_STORAGE) || '';
    return key ? new HttpHeaders({ 'X-Admin-Key': key }) : new HttpHeaders();
  }

  deleteComment(commentId: number): Observable<any> {
    return this.http.delete(`${API_BASE_URL}/comments/${commentId}`, { headers: this.adminHeaders() });
  }

  toggleBookmark(article: Article): Observable<Article> {
    return this.http.put<Article>(
      `${API_BASE_URL}/articles/${article.id}`,
      { isBookmarked: !article.isBookmarked },
      { headers: this.adminHeaders() }
    );
  }

  private getArticlesFromBackend(params: {
    category?: string;
    search?: string;
    sentiment?: string;
    bookmarked?: boolean;
    sort?: 'latest' | 'popular';
    limit?: number;
  }): Observable<Article[]> {
    if (!this.isBrowser()) {
      return of([]);
    }
    const query = new URLSearchParams();
    if (params.category) query.set('category', params.category);
    if (params.search) query.set('search', params.search);
    if (params.sentiment) query.set('sentiment', params.sentiment);
    if (params.bookmarked) query.set('bookmarked', 'true');
    if (params.sort) query.set('sort', params.sort);
    if (params.limit) query.set('limit', String(params.limit));

    return this.http
      .get<BackendArticlesResponse>(`${API_BASE_URL}/articles?${query.toString()}`)
      .pipe(map((res) => (Array.isArray(res?.items) ? res.items : [])));
  }

  private fetchCategoryFromPublicApi(normalizedCategory: string): Observable<Article[]> {
    const cacheKey = `${this.CACHE_KEY}_${normalizedCategory}`;
    const cached = this.getCache(cacheKey);
    if (cached) return of(cached);

    const endpoint = this.categoryEndpointMap[normalizedCategory] ?? normalizedCategory;
    const url = `https://berita-indo-api-next.vercel.app/api/cnn-news/${endpoint}`;
    return this.http.get<ApiResponse>(url).pipe(
      map((res) => {
        if (!res || !Array.isArray(res.data) || res.data.length === 0) throw new Error('empty');
        return this.mapArticles(res.data.slice(0, 20), normalizedCategory);
      }),
      tap((articles) => this.setCache(articles, cacheKey)),
      catchError(() =>
        this.fetchFromPublicApi('', 'terbaru').pipe(
          map((articles) => {
            const label = this.getCategoryLabel(normalizedCategory);
            const filtered = articles.filter((a) => a.category === label);
            return filtered.length > 0 ? filtered : articles;
          })
        )
      )
    );
  }

  private fetchFromPublicApi(endpoint: string, category: string): Observable<Article[]> {
    const cacheKey = `${this.CACHE_KEY}_${category}`;
    const cached = this.getCache(cacheKey);
    if (cached) return of(cached);

    const url = endpoint === ''
      ? 'https://berita-indo-api-next.vercel.app/api/cnn-news'
      : `https://berita-indo-api-next.vercel.app/api/cnn-news/${endpoint}`;

    return this.http.get<ApiResponse>(url).pipe(
      map((res) => {
        if (!res || !Array.isArray(res.data)) return [];
        return this.mapArticles(res.data.slice(0, 20), category);
      }),
      tap((articles) => this.setCache(articles, cacheKey)),
      catchError((err) => {
        console.error(`Error fetching "${category}":`, err);
        return of([]);
      })
    );
  }

  private findInFallbackCaches(id: string): Observable<Article | undefined> {
    if (this.isBrowser()) {
      for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        if (!key || !key.startsWith(this.CACHE_KEY)) continue;
        const list = this.getCache(key);
        const hit = list?.find((a) => a.id === id);
        if (hit) return of(hit);
      }
    }
    return this.fetchFromPublicApi('', 'terbaru').pipe(
      map((articles) => articles.find((a) => a.id === id))
    );
  }

  private mapArticles(data: any[], category = 'terbaru'): Article[] {
    const fallbackLabel = this.getCategoryLabel(category);
    return data
      .filter((item) => item && item.title && item.link)
      .map((item) => {
        const detectedLabel = this.detectCategoryFromUrl(item.link) ?? fallbackLabel;
        return {
          id: this.makeId(item.link),
          title: item.title || '',
          link: item.link || '',
          contentSnippet: item.contentSnippet || '',
          isoDate: item.isoDate || new Date().toISOString(),
          image: {
            small: this.upgradeDetikImageUrl(item.image?.small || item.image?.large || '', 650),
            large: this.upgradeDetikImageUrl(item.image?.large || item.image?.small || '', 1200),
          },
          excerpt: item.contentSnippet || '',
          category: detectedLabel,
          date: item.isoDate
            ? new Date(item.isoDate).toLocaleDateString('id-ID', {
                day: 'numeric',
                month: 'long',
                year: 'numeric',
              })
            : '',
          author: 'CNN Indonesia',
          sourceName: 'CNN Indonesia',
          readTime: item.contentSnippet ? Math.max(1, Math.ceil(item.contentSnippet.length / 200)) : 2,
          tags: ['CNN', detectedLabel],
          sentiment: 'Netral',
        };
      });
  }

  private upgradeDetikImageUrl(url: string, minWidth: number): string {
    if (!url || !url.toLowerCase().includes('detik.net.id')) return url;
    try {
      const parsed = new URL(url.trim());
      const current = parsed.searchParams.get('w');
      if (current && /^\d+$/.test(current) && Number(current) < minWidth) {
        parsed.searchParams.set('w', String(minWidth));
        if (!parsed.searchParams.has('q')) parsed.searchParams.set('q', '90');
        return parsed.toString();
      }
    } catch {
      // ignore invalid URLs
    }
    return url;
  }

  private detectCategoryFromUrl(link: string): string | null {
    try {
      const segments = new URL(link).pathname.split('/').filter(Boolean);
      for (const seg of segments) {
        if (this.urlCategoryMap[seg]) return this.urlCategoryMap[seg];
      }
    } catch {
      // ignore invalid URLs
    }
    return null;
  }

  private makeId(link: string): string {
    let hash = 0;
    for (let i = 0; i < link.length; i++) {
      hash = (hash << 5) - hash + link.charCodeAt(i);
      hash |= 0;
    }
    return (hash >>> 0).toString(36).padStart(7, '0');
  }

  private getCategoryLabel(category: string): string {
    const labels: Record<string, string> = {
      terbaru: 'Terbaru',
      nasional: 'Nasional',
      internasional: 'Internasional',
      ekonomi: 'Ekonomi',
      olahraga: 'Olahraga',
      hiburan: 'Hiburan',
      teknologi: 'Teknologi',
      politik: 'Politik',
      kesehatan: 'Kesehatan',
      otomotif: 'Otomotif',
      'gaya-hidup': 'Gaya Hidup',
      'gaya hidup': 'Gaya Hidup',
    };
    return labels[category] ?? 'Terbaru';
  }

  private getCache(key: string): Article[] | null {
    if (!this.isBrowser()) return null;
    try {
      const data = localStorage.getItem(key);
      if (!data) return null;
      const parsed = JSON.parse(data);
      if (Date.now() - parsed.timestamp > this.CACHE_EXPIRY) {
        localStorage.removeItem(key);
        return null;
      }
      return parsed.articles;
    } catch {
      return null;
    }
  }

  private setCache(articles: Article[], key: string): void {
    if (!this.isBrowser() || articles.length === 0) return;
    try {
      localStorage.setItem(key, JSON.stringify({ timestamp: Date.now(), articles }));
    } catch {
      // ignore quota error
    }
  }
}
