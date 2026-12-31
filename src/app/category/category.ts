import { Component, DestroyRef, computed, inject, OnInit, PLATFORM_ID, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { isPlatformBrowser } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { CommonModule } from '@angular/common';
import { catchError, of, switchMap, tap } from 'rxjs';
import { NewsService, Article } from '../news.service';
import { NavbarComponent } from '../navbar/navbar';

interface NavItem {
  label: string;
  slug: string;
  category: string | null; // null = semua (terbaru)
}

const NAV_ITEMS: NavItem[] = [
  { label: 'Terbaru',       slug: 'terbaru',           category: null },
  { label: 'Banjir',        slug: 'banjir',            category: 'Banjir' },
  { label: 'Gempa Bumi',    slug: 'gempa-bumi',        category: 'Gempa Bumi' },
  { label: 'Tanah Longsor', slug: 'tanah-longsor',     category: 'Tanah Longsor' },
  { label: 'Tsunami',       slug: 'tsunami',           category: 'Tsunami' },
  { label: 'Erupsi Gunung', slug: 'erupsi-gunung-api', category: 'Erupsi Gunung' },
  { label: 'Puting Beliung', slug: 'puting-beliung',   category: 'Puting Beliung' },
  { label: 'Karhutla',      slug: 'kebakaran-hutan',   category: 'Karhutla' },
  { label: 'Kekeringan',    slug: 'kekeringan',        category: 'Kekeringan' },
  { label: 'Bencana Umum',  slug: 'bencana-umum',      category: 'Bencana Umum' },
];

@Component({
  selector: 'app-category',
  standalone: true,
  imports: [CommonModule, RouterLink, NavbarComponent],
  templateUrl: './category.html',
  styleUrl: './category.css',
})
export class CategoryComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly newsService = inject(NewsService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly platformId = inject(PLATFORM_ID);

  readonly currentSlug = signal('terbaru');
  readonly searchQuery = signal('');
  readonly currentPage = signal(1);
  readonly pageSize = 9;

  readonly loading = signal(true);
  readonly error = signal<string | null>(null);
  readonly year = new Date().getFullYear();

  readonly navItems = NAV_ITEMS;

  readonly navLinks = [
    { label: 'Beranda', href: '/' },
    ...NAV_ITEMS.map((n) => ({ label: n.label, href: `/kategori/${n.slug}` })),
  ];

  readonly currentNav = computed(() =>
    NAV_ITEMS.find((n) => n.slug === this.currentSlug()) ?? NAV_ITEMS[0],
  );

  readonly allArticles = signal<Article[]>([]); // To be populated via API later


  readonly filtered = computed(() => {
    const q = this.searchQuery().trim().toLowerCase();
    const articles = this.allArticles();
    if (!q) return articles;
    return articles.filter(
      (a) => a.title.toLowerCase().includes(q) || a.contentSnippet.toLowerCase().includes(q),
    );
  });

  readonly totalPages = computed(() =>
    Math.max(1, Math.ceil(this.filtered().length / this.pageSize)),
  );

  readonly paged = computed(() => {
    const list = this.filtered();
    const start = (this.currentPage() - 1) * this.pageSize;
    return list.slice(start, start + this.pageSize);
  });

  readonly pageNumbers = computed(() =>
    Array.from({ length: this.totalPages() }, (_, i) => i + 1),
  );

  ngOnInit(): void {
    this.route.paramMap
      .pipe(
        tap((params) => {
          const slug = params.get('slug') ?? 'terbaru';
          this.currentSlug.set(slug);
          this.currentPage.set(1);
          this.searchQuery.set('');
          this.loading.set(true);
          this.error.set(null);
          if (isPlatformBrowser(this.platformId)) {
            window.scrollTo({ top: 0, behavior: 'smooth' });
          }
        }),
        switchMap((params) => {
          const slug = params.get('slug') ?? 'terbaru';
          return this.newsService.getNewsByCategory(slug).pipe(
            catchError(() => {
              this.error.set('Gagal memuat berita kategori ini.');
              return of([] as Article[]);
            })
          );
        }),
        takeUntilDestroyed(this.destroyRef)
      )
      .subscribe((data) => {
        this.allArticles.set(data);
        this.loading.set(false);
      });
  }

  fetchNews(slug: string): void {
    this.loading.set(true);
    this.error.set(null);
    this.newsService
      .getNewsByCategory(slug)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (data) => {
          this.allArticles.set(data);
          this.loading.set(false);
        },
        error: () => {
          this.error.set('Gagal memuat berita kategori ini.');
          this.loading.set(false);
        },
      });
  }

  onSearch(ev: Event): void {
    this.searchQuery.set((ev.target as HTMLInputElement).value);
    this.currentPage.set(1);
  }

  setPage(p: number): void {
    if (p >= 1 && p <= this.totalPages()) {
      this.currentPage.set(p);
      if (isPlatformBrowser(this.platformId)) {
        window.scrollTo({ top: 140, behavior: 'smooth' });
      }
    }
  }

  navigateToArticle(id: string): void {
    this.router.navigate(['/berita', id]);
  }

  navigateToCategory(slug: string): void {
    this.router.navigate(['/kategori', slug]);
  }

  getCategoryColor(category: string): string {
    const map: Record<string, string> = {
      Terbaru:         '#1e88e5',
      Banjir:          '#2563eb',
      'Gempa Bumi':    '#dc2626',
      'Tanah Longsor': '#b45309',
      Tsunami:         '#0369a1',
      'Erupsi Gunung': '#ea580c',
      'Puting Beliung': '#4f46e5',
      Karhutla:        '#b91c1c',
      Kekeringan:      '#ca8a04',
      'Bencana Umum':  '#0f766e',
    };
    return map[category] ?? '#0f766e';
  }

  handleImageError(event: Event): void {
    const img = event.target as HTMLImageElement;
    if (img.src.includes('data:image')) return;
    img.src =
      "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='800' height='500' viewBox='0 0 800 500'%3E%3Crect width='800' height='500' fill='%23f3f4f6'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' font-family='sans-serif' font-size='20' fill='%239ca3af'%3EBerita Kini%3C/text%3E%3C/svg%3E";
  }

  getCategoryEmoji(slug: string): string {
    const map: Record<string, string> = {
      terbaru:             '🚨',
      banjir:              '🌊',
      'gempa-bumi':        '🌋',
      'tanah-longsor':     '⛰️',
      tsunami:             '🌊',
      'erupsi-gunung-api': '🌋',
      'puting-beliung':    '🌪️',
      'kebakaran-hutan':   '🔥',
      kekeringan:          '☀️',
      'bencana-umum':      '🛡️',
    };
    return map[slug] ?? '📰';
  }
}
