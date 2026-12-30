import { Component, computed, inject, signal, OnInit, PLATFORM_ID } from '@angular/core';
import { CommonModule, isPlatformBrowser } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import { NewsService, Article, CommentItem } from '../news.service';
import { AutomationService } from '../automation.service';
import { NavbarComponent } from '../navbar/navbar';

interface DisplayComment {
  id: string;
  dbId: number | null;
  name: string;
  initial: string;
  color: string;
  time: string;
  text: string;
  isReply?: boolean;
}

@Component({
  selector: 'app-news-detail',
  standalone: true,
  imports: [CommonModule, RouterLink, NavbarComponent],
  templateUrl: './news-detail.html',
  styleUrl: './news-detail.css',
})
export class NewsDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly newsService = inject(NewsService);
  private readonly auto = inject(AutomationService);
  private readonly platformId = inject(PLATFORM_ID);

  readonly article = signal<Article | undefined>(undefined);
  readonly loading = signal(true);
  readonly loadingRelated = signal(true);
  readonly showToast = signal(false);
  readonly toastText = signal('✓ Tautan disalin!');

  readonly dbComments = signal<CommentItem[]>([]);
  readonly commentAuthor = signal('Pembaca');
  readonly newCommentText = signal('');
  readonly replyToId = signal<number | null>(null);
  readonly replyToName = signal<string | null>(null);
  readonly summarizing = signal(false);
  readonly aiError = signal<string | null>(null);

  readonly related = signal<Article[]>([]);

  readonly comments = computed<DisplayComment[]>(() => {
    const stored = this.dbComments().map((c) => ({
      id: `db-${c.id}`,
      dbId: c.id,
      name: c.author_name,
      initial: (c.author_name || 'P').charAt(0).toUpperCase(),
      color: c.parent_id ? '#0f766e' : '#1e88e5',
      time: this.formatRelativeTime(c.created_at),
      text: c.body,
      isReply: c.parent_id !== null,
    }));
    return stored;
  });

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      const id = params.get('id') ?? '';
      this.aiError.set(null);
      this.cancelReply();
      this.fetchArticle(id);
      if (isPlatformBrowser(this.platformId)) {
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    });
  }

  private fetchArticle(id: string): void {
    this.loading.set(true);
    this.loadingRelated.set(true);
    this.related.set([]);
    this.dbComments.set([]);

    this.newsService.getArticleById(id, true).subscribe({
      next: (found) => {
        this.article.set(found);
        this.loading.set(false);
        if (found) {
          this.loadComments(found.id);
        }
        this.newsService.getLatestNews(25).subscribe({
          next: (list) => {
            const others = found ? list.filter((x) => x.id !== found.id) : list;
            this.related.set(others.slice(0, 5));
            this.loadingRelated.set(false);
          },
          error: () => this.loadingRelated.set(false),
        });
      },
      error: () => {
        this.loading.set(false);
        this.loadingRelated.set(false);
      },
    });
  }

  private loadComments(articleId: string): void {
    this.newsService.getComments(articleId).subscribe({
      next: (rows) => this.dbComments.set(rows),
      error: () => {},
    });
  }

  private flashToast(msg: string): void {
    this.toastText.set(msg);
    this.showToast.set(true);
    setTimeout(() => this.showToast.set(false), 2600);
  }

  private formatRelativeTime(iso: string): string {
    try {
      const d = new Date(iso);
      return d.toLocaleString('id-ID', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    } catch {
      return iso;
    }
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

  sentimentColor(sentiment?: string): string {
    if (sentiment === 'Positif') return '#16a34a';
    if (sentiment === 'Negatif') return '#dc2626';
    return '#64748b';
  }

  handleImageError(event: Event): void {
    const img = event.target as HTMLImageElement;
    if (img.src.includes('data:image')) return;
    img.src =
      "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='800' height='500' viewBox='0 0 800 500'%3E%3Crect width='800' height='500' fill='%23f3f4f6'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' font-family='sans-serif' font-size='20' fill='%239ca3af'%3EBerita Kini%3C/text%3E%3C/svg%3E";
  }

  toggleBookmark(): void {
    const a = this.article();
    if (!a) return;
    this.newsService.toggleBookmark(a).subscribe({
      next: (updated) => {
        this.article.set(updated);
        this.flashToast(updated.isBookmarked ? '★ Disimpan ke bookmark SQLite!' : 'Bookmark dihapus.');
      },
      error: (err) =>
        this.flashToast(
          err?.status === 401
            ? 'Masukkan Admin Key di halaman Studio AI untuk mengubah bookmark.'
            : 'Backend Python offline — bookmark butuh server aktif.'
        ),
    });
  }

  generateAiSummary(): void {
    const a = this.article();
    if (!a) return;
    this.summarizing.set(true);
    this.aiError.set(null);
    this.auto
      .summarizeArticle(a.id)
      .pipe(finalize(() => this.summarizing.set(false)))
      .subscribe({
        next: (res) => {
          this.article.set(res.article);
          this.flashToast('✨ Ringkasan Gemini AI disimpan ke SQLite!');
        },
        error: (err) => {
          this.aiError.set(
            err?.status === 401
              ? 'Ringkasan AI memerlukan Akses Admin (buka di halaman Studio AI).'
              : err?.error?.detail || 'Gemini AI belum tersedia atau backend offline.'
          );
        },
      });
  }

  copyLink(): void {
    if (!isPlatformBrowser(this.platformId)) return;
    navigator.clipboard.writeText(window.location.href).then(() => {
      this.flashToast('✓ Tautan disalin!');
    });
  }

  shareOn(platform: 'fb' | 'tw' | 'wa'): void {
    if (!isPlatformBrowser(this.platformId)) return;
    const url = encodeURIComponent(window.location.href);
    const title = encodeURIComponent(this.article()?.title || '');
    let shareUrl = '';
    if (platform === 'fb') shareUrl = `https://www.facebook.com/sharer/sharer.php?u=${url}`;
    else if (platform === 'tw') shareUrl = `https://twitter.com/intent/tweet?url=${url}&text=${title}`;
    else if (platform === 'wa') shareUrl = `https://wa.me/?text=${title}%20${url}`;
    if (shareUrl) window.open(shareUrl, '_blank');
  }

  startReply(comment: DisplayComment): void {
    if (comment.dbId === null) return;
    this.replyToId.set(comment.dbId);
    this.replyToName.set(comment.name);
  }

  cancelReply(): void {
    this.replyToId.set(null);
    this.replyToName.set(null);
  }

  submitComment(): void {
    const a = this.article();
    const text = this.newCommentText().trim();
    if (!a || !text) return;

    this.newsService.addComment(a.id, this.commentAuthor().trim() || 'Pembaca', text, this.replyToId()).subscribe({
      next: (saved) => {
        this.dbComments.update((prev) => [saved, ...prev]);
        this.newCommentText.set('');
        this.cancelReply();
        this.flashToast('✓ Komentar tersimpan permanen di SQLite!');
      },
      error: () => this.flashToast('Gagal menyimpan komentar. Pastikan backend Python berjalan.'),
    });
  }

  removeComment(comment: DisplayComment): void {
    if (comment.dbId === null) return;
    this.newsService.deleteComment(comment.dbId).subscribe({
      next: () => {
        this.dbComments.update((prev) => prev.filter((c) => c.id !== comment.dbId));
        this.flashToast('Komentar dihapus.');
      },
      error: (err) =>
        this.flashToast(
          err?.status === 401
            ? 'Hapus komentar membutuhkan Admin Key (buka di halaman Studio AI).'
            : 'Gagal menghapus komentar.'
        ),
    });
  }
}
