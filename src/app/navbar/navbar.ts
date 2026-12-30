import { Component, DestroyRef, OnInit, PLATFORM_ID, inject, signal, HostListener, ViewChild, ElementRef } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { CommonModule, isPlatformBrowser } from '@angular/common';
import { Router } from '@angular/router';
import { Subject, debounceTime, distinctUntilChanged, of, switchMap } from 'rxjs';
import { NewsService, Article } from '../news.service';

@Component({
  selector: 'app-navbar',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './navbar.html',
  styleUrl: './navbar.css',
})
export class NavbarComponent implements OnInit {
  private readonly router = inject(Router);
  private readonly newsService = inject(NewsService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly platformId = inject(PLATFORM_ID);
  private readonly searchTerms$ = new Subject<string>();

  readonly menuOpen = signal(false);
  readonly searchOpen = signal(false);
  readonly searchQuery = signal('');
  readonly scrolled = signal(false);
  readonly tickerPaused = signal(false);
  readonly breakingItems = signal<Article[]>([]);

  toggleTicker(): void {
    this.tickerPaused.update((v) => !v);
  }
  readonly todayLabel = new Date().toLocaleDateString('id-ID', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });

  @ViewChild('searchInput') searchInput!: ElementRef<HTMLInputElement>;

  readonly navItems = [
    { label: 'Terbaru', slug: 'terbaru' },
    { label: 'Nasional', slug: 'nasional' },
    { label: 'Internasional', slug: 'internasional' },
    { label: 'Ekonomi', slug: 'ekonomi' },
    { label: 'Olahraga', slug: 'olahraga' },
    { label: 'Hiburan', slug: 'hiburan' },
    { label: 'Teknologi', slug: 'teknologi' },
    { label: 'Gaya Hidup', slug: 'gaya-hidup' },
    { label: 'Otomotif', slug: 'otomotif' },
    { label: 'Politik', slug: 'politik' },
    { label: 'Kesehatan', slug: 'kesehatan' },
  ];

  readonly searchResults = signal<Article[]>([]);

  constructor() {
    this.searchTerms$
      .pipe(
        debounceTime(300),
        distinctUntilChanged(),
        switchMap((q) => (q.trim().length >= 2 ? this.newsService.searchNews(q.trim()) : of([]))),
        takeUntilDestroyed(this.destroyRef)
      )
      .subscribe((res) => this.searchResults.set(res));
  }

  ngOnInit(): void {
    if (!isPlatformBrowser(this.platformId)) return;
    this.newsService
      .getLatestNews(8)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (list) => this.breakingItems.set(list.slice(0, 8)),
        error: () => {},
      });
  }

  get currentPath(): string {
    return this.router.url;
  }

  isActive(slug: string): boolean {
    return this.currentPath.startsWith('/kategori/' + slug);
  }

  isHomeActive(): boolean {
    return this.currentPath === '/';
  }

  isStudioActive(): boolean {
    return this.currentPath.startsWith('/studio');
  }

  isSubscribeActive(): boolean {
    return this.currentPath.startsWith('/langganan');
  }

  goToStudio() {
    this.closeMenu();
    this.router.navigate(['/studio']);
  }

  goToSubscribe() {
    this.closeMenu();
    this.router.navigate(['/langganan']);
  }

  applySuggestion(term: string) {
    this.searchQuery.set(term);
    this.searchTerms$.next(term);
  }

  handleImageError(event: Event): void {
    const img = event.target as HTMLImageElement;
    if (img.src.includes('data:image')) return;
    img.src =
      "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120'%3E%3Crect width='120' height='120' fill='%23e5e7eb'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' font-family='sans-serif' font-size='12' fill='%236b7280'%3EBerita%3C/text%3E%3C/svg%3E";
  }

  @HostListener('window:scroll')
  onScroll(): void {
    this.scrolled.set(window.scrollY > 20);
  }

  @HostListener('document:keydown.escape')
  onKeydownHandler(): void {
    if (this.searchOpen()) {
      this.closeSearch();
    } else if (this.menuOpen()) {
      this.closeMenu();
    }
  }

  @HostListener('document:keydown', ['$event'])
  onGlobalShortcut(event: KeyboardEvent): void {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      if (this.searchOpen()) {
        this.closeSearch();
      } else {
        this.openSearch();
      }
    }
  }

  toggleMenu() {
    this.menuOpen.update((v) => !v);
  }

  closeMenu() {
    this.menuOpen.set(false);
  }

  openSearch() {
    this.searchOpen.set(true);
    setTimeout(() => this.searchInput?.nativeElement.focus(), 100);
  }

  closeSearch() {
    this.searchOpen.set(false);
    this.searchQuery.set('');
    this.searchResults.set([]);
  }

  onSearchInput(ev: Event) {
    const q = (ev.target as HTMLInputElement).value;
    this.searchQuery.set(q);
    if (q.trim().length < 2) {
      this.searchResults.set([]);
    }
    this.searchTerms$.next(q);
  }

  goToArticle(id: string) {
    this.closeSearch();
    this.closeMenu();
    this.router.navigate(['/berita', id]);
  }

  goToCategory(slug: string) {
    this.closeMenu();
    this.router.navigate(['/kategori', slug]);
  }

  goHome() {
    this.closeMenu();
    this.router.navigate(['/']);
  }

  getCategoryColor(category: string): string {
    const map: Record<string, string> = {
      Terbaru: '#1e88e5',
      Nasional: '#2563eb',
      Internasional: '#7c3aed',
      Ekonomi: '#065f46',
      Olahraga: '#16a34a',
      Hiburan: '#ea580c',
      'Gaya Hidup': '#db2777',
      Kesehatan: '#0891b2',
      Otomotif: '#d97706',
      Teknologi: '#0f766e',
      Politik: '#dc2626',
      Foto: '#6d28d9',
      Video: '#9333ea',
    };
    return map[category] ?? '#1e88e5';
  }
}
