import { CommonModule, isPlatformBrowser } from '@angular/common';
import { Component, OnDestroy, OnInit, PLATFORM_ID, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import {
  AlertRule,
  AnalyticsResponse,
  AutomationService,
  NotificationLog,
  OcrAnalysisResult,
  OcrEngineStatus,
  OcrSampleItem,
  PipelineProgressStatus,
  ScrapeLog,
} from '../automation.service';
import { NavbarComponent } from '../navbar/navbar';
import { Article, NewsService } from '../news.service';

type StudioTab = 'overview' | 'pipeline' | 'ocr' | 'database' | 'alerts';

@Component({
  selector: 'app-studio',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink, NavbarComponent],
  templateUrl: './studio.html',
  styleUrl: './studio.css',
})
export class StudioComponent implements OnInit, OnDestroy {
  private readonly auto = inject(AutomationService);
  private readonly news = inject(NewsService);
  private readonly platformId = inject(PLATFORM_ID);

  readonly activeTab = signal<StudioTab>('overview');
  readonly backendOnline = signal<boolean | null>(null);
  readonly adminKeyInput = signal('');
  readonly adminUnlocked = signal(false);
  readonly busyMessage = signal<string | null>(null);
  readonly toast = signal<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Overview / Analytics
  readonly analytics = signal<AnalyticsResponse | null>(null);
  readonly categories = signal<Array<{ slug: string; name: string; color: string }>>([]);

  // Pipeline & Excel / Backup / Sheets
  readonly pipelineLogs = signal<ScrapeLog[]>([]);
  readonly pipelineResult = signal<any | null>(null);
  readonly pipelineStatus = signal<PipelineProgressStatus | null>(null);
  readonly backupHistory = signal<Array<{ filename: string; size: number; created_at: string }>>([]);
  readonly backupVerifyMsg = signal<string | null>(null);
  readonly excelPreview = signal<any | null>(null);
  readonly sheetsStatus = signal<any | null>(null);
  readonly sheetsResult = signal<any | null>(null);
  readonly pipelineLimit = signal(10);
  readonly pipelineKeyword = signal('');
  readonly pipelineSyncSheets = signal(true);
  readonly pipelineNotify = signal(true);
  private pollTimer: any = null;

  // Hybrid OCR + Gemini VLM
  readonly ocrEngine = signal<OcrEngineStatus | null>(null);
  readonly ocrSamples = signal<OcrSampleItem[]>([]);
  readonly ocrHistory = signal<OcrAnalysisResult[]>([]);
  readonly selectedSample = signal<string>('sample_01.png');
  readonly selectedFile = signal<File | null>(null);
  readonly selectedPreviewUrl = signal<string | null>(null);
  readonly ocrMode = signal<'ocr_only' | 'ocr_llm' | 'hybrid_compare'>('hybrid_compare');
  readonly ocrResult = signal<OcrAnalysisResult | null>(null);
  readonly ocrOutputTail = signal('');
  readonly showRawOcr = signal(false);

  imageTypeLabel(kind?: string): string {
    const map: Record<string, string> = {
      infografis_ber_teks: 'Infografis Berteks',
      foto_kejadian: 'Foto Kejadian',
      dokumen_pengumuman: 'Dokumen / Pengumuman',
      tangkapan_layar_berita: 'Screenshot Berita',
    };
    return kind ? (map[kind] || kind) : 'Foto / Dokumen';
  }

  severityColor(level?: string): string {
    if (level === 'Kritis' || level === 'Tinggi') return '#dc2626';
    if (level === 'Sedang') return '#d97706';
    if (level === 'Rendah') return '#16a34a';
    return '#64748b';
  }

  // Database CRUD + Pagination
  readonly dbArticles = signal<Article[]>([]);
  readonly dbTotal = signal(0);
  readonly dbPage = signal(1);
  readonly dbPageSize = 15;
  readonly dbTotalPages = computed(() => Math.max(1, Math.ceil(this.dbTotal() / this.dbPageSize)));
  readonly dbSearch = signal('');
  readonly dbCategory = signal('all');
  readonly showCreateForm = signal(false);
  readonly newTitle = signal('');
  readonly newLink = signal('');
  readonly newSnippet = signal('');
  readonly newCategory = signal('banjir');
  readonly newSource = signal('Input Manual');

  // Custom Confirm Modal (pengganti browser confirm())
  readonly confirmModal = signal<{ title: string; message: string; action: () => void } | null>(null);

  // Alerts, Subscribers, Notifications
  readonly alerts = signal<AlertRule[]>([]);
  readonly subscribers = signal<any[]>([]);
  readonly notifLogs = signal<NotificationLog[]>([]);
  readonly notifTail = signal('');
  readonly newAlertKeyword = signal('');
  readonly newAlertChannel = signal('log');
  readonly testSubject = signal('[Berita Kini] Digest Berita Pilihan');
  readonly testMessage = signal('');
  readonly testAttachExcel = signal(false);

  readonly maxCategoryCount = computed(() => {
    const list = this.analytics()?.by_category ?? [];
    return Math.max(1, ...list.map((c) => c.count));
  });

  readonly maxSourceCount = computed(() => {
    const list = this.analytics()?.by_source ?? [];
    return Math.max(1, ...list.map((s) => s.count));
  });

  readonly maxKeywordCount = computed(() => {
    const list = this.analytics()?.top_keywords ?? [];
    return Math.max(1, ...list.map((k) => k.count));
  });

  readonly totalSentiment = computed(() => {
    const list = this.analytics()?.by_sentiment ?? [];
    return Math.max(1, list.reduce((sum, x) => sum + x.count, 0));
  });

  ngOnInit(): void {
    if (!isPlatformBrowser(this.platformId)) return;
    const savedKey = this.auto.getAdminKey();
    if (savedKey) {
      this.adminKeyInput.set(savedKey);
      this.auto.verifyAdminKey(savedKey).subscribe({
        next: () => this.adminUnlocked.set(true),
        error: () => {
          this.auto.clearAdminKey();
          this.adminUnlocked.set(false);
        },
      });
    }
    this.refreshAll();
  }

  unlockAdmin(): void {
    const key = this.adminKeyInput().trim();
    if (!key) {
      this.notify('err', 'Masukkan ADMIN_API_KEY dari file .env terlebih dahulu.');
      return;
    }
    this.auto.verifyAdminKey(key).subscribe({
      next: () => {
        this.auto.setAdminKey(key);
        this.adminUnlocked.set(true);
        this.notify('ok', 'Akses Admin berhasil dibuka untuk sesi browser ini.');
        this.loadAlertsData();
        this.loadPipelineData();
      },
      error: (err) => {
        this.adminUnlocked.set(false);
        this.notify('err', err?.error?.detail || 'Admin Key tidak valid.');
      },
    });
  }

  lockAdmin(): void {
    this.auto.clearAdminKey();
    this.adminKeyInput.set('');
    this.adminUnlocked.set(false);
    this.subscribers.set([]);
    this.notifLogs.set([]);
    this.notifTail.set('');
    this.backupHistory.set([]);
    this.backupVerifyMsg.set(null);
    this.notify('ok', 'Sesi Admin dikunci.');
  }

  downloadArtifact(
    key: 'excel' | 'raw-csv' | 'processed-csv' | 'ocr-txt' | 'notification-log' | 'backup-zip' | 'backup-db',
    filename: string
  ): void {
    this.auto.downloadArtifactBlob(key).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
      },
      error: (err) => {
        this.notify(
          'err',
          err?.status === 401
            ? 'Masukkan Admin Key terlebih dahulu untuk mengunduh artefak.'
            : 'File belum tersedia atau akses ditolak.'
        );
      },
    });
  }

  ngOnDestroy(): void {
    this.stopPipelinePolling();
  }

  private startPipelinePolling(): void {
    this.stopPipelinePolling();
    this.pollTimer = setInterval(() => {
      this.auto.getPipelineStatus().subscribe({
        next: (st) => {
          this.pipelineStatus.set(st);
          if (!st.running) {
            this.stopPipelinePolling();
            this.busyMessage.set(null);
            if (st.last_status === 'success') {
              this.pipelineResult.set(st.last_result);
              this.notify('ok', st.last_result?.message || 'Pipeline selesai!');
              this.refreshAll();
            } else if (st.last_status === 'error') {
              this.notify('err', st.last_error || 'Pipeline gagal dijalankan.');
            }
          }
        },
        error: () => {
          this.stopPipelinePolling();
          this.busyMessage.set(null);
        },
      });
    }, 900);
  }

  private stopPipelinePolling(): void {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  closeConfirmModal(): void {
    this.confirmModal.set(null);
  }

  runConfirmModal(): void {
    const modal = this.confirmModal();
    this.confirmModal.set(null);
    modal?.action();
  }

  triggerAnonymizePii(): void {
    this.confirmModal.set({
      title: 'Samarkan Data Pribadi (PII)',
      message: 'Hapus daftar subscriber & samarkan pesan form bantuan di SQLite sebelum pengumpulan tugas UAS?',
      action: () => {
        this.auto.anonymizePii().subscribe({
          next: (res) => {
            this.notify('ok', `PII disamarkan: ${res.subscribers_removed} subscriber dihapus, ${res.notification_rows_redacted} log di-redact.`);
            this.loadAlertsData();
            this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
          },
          error: (err) => this.notify('err', err?.error?.detail || 'Masukkan Admin Key terlebih dahulu.'),
        });
      },
    });
  }

  switchTab(tab: StudioTab): void {
    this.activeTab.set(tab);
    if (tab === 'database' && this.dbArticles().length === 0) {
      this.loadDbArticles();
    } else if (tab === 'alerts') {
      this.loadAlertsData();
    } else if (tab === 'ocr') {
      this.loadOcrData();
    } else if (tab === 'pipeline') {
      this.loadPipelineData();
    }
  }

  private notify(type: 'ok' | 'err', text: string): void {
    this.toast.set({ type, text });
    setTimeout(() => {
      if (this.toast()?.text === text) this.toast.set(null);
    }, 4500);
  }

  refreshAll(): void {
    this.auto.getAnalytics().subscribe({
      next: (res) => {
        this.backendOnline.set(true);
        this.analytics.set(res);
      },
      error: () => {
        this.backendOnline.set(false);
      },
    });
    this.auto.getCategories().subscribe({ next: (c) => this.categories.set(c), error: () => {} });
    this.loadPipelineData();
    this.loadOcrData();
    this.loadDbArticles();
    this.loadAlertsData();
  }

  loadPipelineData(): void {
    this.auto.getPipelineLogs().subscribe({ next: (r) => this.pipelineLogs.set(r), error: () => {} });
    this.auto.getPipelineStatus().subscribe({ next: (st) => this.pipelineStatus.set(st), error: () => {} });
    this.auto.getSheetsStatus().subscribe({ next: (r) => this.sheetsStatus.set(r), error: () => {} });
    this.auto.readExcel().subscribe({ next: (r) => this.excelPreview.set(r), error: () => {} });
    if (this.auto.getAdminKey()) {
      this.auto.getBackupHistory().subscribe({ next: (h) => this.backupHistory.set(h), error: () => {} });
    }
  }

  triggerVerifyBackup(): void {
    if (!this.requireAdminForAction()) return;
    this.backupVerifyMsg.set(null);
    this.auto.verifyBackup().subscribe({
      next: (res) => {
        if (res.valid) {
          const msg = `✓ Backup ZIP sehat: ${res.files_in_zip} file, ${res.articles_in_backup} artikel lolos PRAGMA integrity_check.`;
          this.backupVerifyMsg.set(msg);
          this.notify('ok', msg);
        } else {
          const msg = `✗ Verifikasi gagal: ${res.error}`;
          this.backupVerifyMsg.set(msg);
          this.notify('err', msg);
        }
      },
      error: (err) => this.notify('err', err?.error?.detail || 'Masukkan Admin Key terlebih dahulu.'),
    });
  }

  loadOcrData(): void {
    this.auto.getOcrStatus().subscribe({
      next: (res) => {
        this.ocrEngine.set(res.engine);
        this.ocrSamples.set(res.samples);
        this.ocrOutputTail.set(res.output_tail);
        if (res.samples.length > 0 && !this.selectedSample()) {
          this.selectedSample.set(res.samples[0].filename);
        }
      },
      error: () => {},
    });
    this.auto.getOcrHistory().subscribe({ next: (h) => this.ocrHistory.set(h), error: () => {} });
  }

  loadDbArticles(resetPage = false): void {
    if (resetPage) this.dbPage.set(1);
    const offset = (this.dbPage() - 1) * this.dbPageSize;
    this.auto
      .getPagedArticles({
        category: this.dbCategory(),
        search: this.dbSearch(),
        limit: this.dbPageSize,
        offset,
      })
      .subscribe({
        next: (res) => {
          this.dbArticles.set(res.items);
          this.dbTotal.set(res.total);
        },
        error: () => {
          this.news.getLatestNews(this.dbPageSize).subscribe({
            next: (items) => {
              this.dbArticles.set(items);
              this.dbTotal.set(items.length);
            },
            error: () => {},
          });
        },
      });
  }

  setDbPage(page: number): void {
    if (page < 1 || page > this.dbTotalPages()) return;
    this.dbPage.set(page);
    this.loadDbArticles();
  }

  loadAlertsData(): void {
    this.auto.getAlerts().subscribe({ next: (r) => this.alerts.set(r), error: () => {} });
    if (!this.auto.getAdminKey()) return;
    this.auto.getSubscribers().subscribe({ next: (r) => this.subscribers.set(r), error: () => {} });
    this.auto.getNotificationLogs().subscribe({
      next: (r) => {
        this.notifLogs.set(r.rows);
        this.notifTail.set(r.log_file_tail);
      },
      error: () => {},
    });
  }

  // ---------- Pipeline Actions ----------

  triggerPipeline(): void {
    if (!this.auto.getAdminKey()) {
      this.notify('err', 'Masukkan Admin Key terlebih dahulu di bar Mode Admin.');
      return;
    }
    this.busyMessage.set('Menjalankan pipeline asinkron (lihat progress 1/7 s.d. 7/7 di bawah)...');
    this.auto
      .startPipelineAsync({
        limitPerSource: this.pipelineLimit(),
        keywordFilter: this.pipelineKeyword().trim() || undefined,
        syncSheets: this.pipelineSyncSheets(),
        sendNotification: this.pipelineNotify(),
      })
      .subscribe({
        next: () => {
          this.pipelineStatus.set({
            running: true,
            job_id: '',
            step_index: 0,
            total_steps: 7,
            step_label: 'Memulai pipeline...',
            progress_pct: 5,
            started_at: '',
            finished_at: '',
            last_status: 'running',
            last_error: '',
            last_result: null,
          });
          this.startPipelinePolling();
        },
        error: (err) => {
          this.busyMessage.set(null);
          this.notify('err', err?.error?.detail || 'Pipeline gagal dimulai.');
        },
      });
  }

  private requireAdminForAction(): boolean {
    if (!this.auto.getAdminKey()) {
      this.notify('err', 'Masukkan ADMIN_API_KEY terlebih dahulu pada bar Mode Admin.');
      return false;
    }
    return true;
  }

  triggerExcel(): void {
    if (!this.requireAdminForAction()) return;
    this.busyMessage.set('Membuat laporan Excel OpenPyXL...');
    this.auto
      .generateExcel()
      .pipe(finalize(() => this.busyMessage.set(null)))
      .subscribe({
        next: (res) => {
          this.notify('ok', `laporan.xlsx dibuat (${res.total_articles} artikel, ${res.sheets?.length} sheet).`);
          this.loadPipelineData();
          this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
        },
        error: (err) => this.notify('err', err?.error?.detail || 'Gagal membuat laporan Excel.'),
      });
  }

  triggerSheetsSync(): void {
    if (!this.requireAdminForAction()) return;
    this.busyMessage.set('Menyinkronkan data dengan Google Sheets...');
    this.auto
      .syncGoogleSheets()
      .pipe(finalize(() => this.busyMessage.set(null)))
      .subscribe({
        next: (res) => {
          this.sheetsResult.set(res);
          this.notify('ok', res.message || 'Sinkronisasi Google Sheets selesai.');
          this.loadAlertsData();
        },
        error: (err) => this.notify('err', err?.error?.detail || 'Gagal sinkronisasi Google Sheets.'),
      });
  }

  triggerBackup(): void {
    if (!this.requireAdminForAction()) return;
    this.busyMessage.set('Membuat backup SQLite & arsip ZIP aman...');
    this.auto
      .runBackup()
      .pipe(finalize(() => this.busyMessage.set(null)))
      .subscribe({
        next: (res) => {
          this.notify('ok', `Backup selesai: ${res.archived_count} file diarsipkan ke backup_data.zip.`);
          this.loadPipelineData();
          this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
        },
        error: (err) => this.notify('err', err?.error?.detail || 'Backup gagal.'),
      });
  }

  // ---------- OCR + Gemini VLM Actions ----------

  sampleUrl(filename: string): string {
    return this.auto.sampleImageUrl(filename);
  }

  onPickSample(filename: string): void {
    this.selectedSample.set(filename);
    this.selectedFile.set(null);
    this.selectedPreviewUrl.set(null);
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this.selectedFile.set(file);
    this.selectedPreviewUrl.set(URL.createObjectURL(file));
  }

  runOcrAnalysis(): void {
    if (!this.requireAdminForAction()) return;
    const mode = this.ocrMode();
    const upload = this.selectedFile();
    this.busyMessage.set(
      mode === 'ocr_only'
        ? 'Menjalankan OCR lokal (Tesseract)...'
        : 'Menjalankan Hybrid OCR Lokal + Gemini VLM Cloud...'
    );

    const req$ = upload
      ? this.auto.analyzeUploadedImage(upload, mode)
      : this.auto.runSampleOcr(this.selectedSample(), mode);

    req$.pipe(finalize(() => this.busyMessage.set(null))).subscribe({
      next: (res) => {
        this.showRawOcr.set(false);
        this.ocrResult.set(res);
        this.notify('ok', `Analisis selesai (${res.filename}) — ${res.vlm_available ? 'Hybrid OCR + Gemini VLM' : 'OCR Lokal'}.`);
        this.loadOcrData();
        this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
      },
      error: (err) => this.notify('err', err?.error?.detail || 'Gagal memproses gambar OCR/VLM.'),
    });
  }

  loadHistoryItem(item: OcrAnalysisResult): void {
    this.showRawOcr.set(false);
    this.ocrResult.set(item);
  }

  // ---------- Database CRUD Actions ----------

  submitCreateArticle(): void {
    if (!this.newTitle().trim() || !this.newLink().trim()) {
      this.notify('err', 'Judul dan URL wajib diisi.');
      return;
    }
    this.auto
      .createArticle({
        title: this.newTitle().trim(),
        link: this.newLink().trim(),
        contentSnippet: this.newSnippet().trim(),
        categorySlug: this.newCategory(),
        sourceName: this.newSource().trim() || 'Input Manual',
      })
      .subscribe({
        next: () => {
          this.notify('ok', 'Artikel baru ditambahkan ke SQLite.');
          this.newTitle.set('');
          this.newLink.set('');
          this.newSnippet.set('');
          this.showCreateForm.set(false);
          this.loadDbArticles();
          this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
        },
        error: (err) => this.notify('err', err?.error?.detail || 'Gagal menambah artikel.'),
      });
  }

  toggleBookmark(art: Article): void {
    this.news.toggleBookmark(art).subscribe({
      next: (updated) => {
        this.dbArticles.update((list) => list.map((a) => (a.id === updated.id ? updated : a)));
        this.notify('ok', updated.isBookmarked ? 'Ditambahkan ke bookmark.' : 'Bookmark dihapus.');
        this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
      },
      error: () => this.notify('err', 'Gagal mengubah bookmark.'),
    });
  }

  removeArticle(art: Article): void {
    this.confirmModal.set({
      title: 'Hapus Artikel',
      message: `Hapus artikel "${art.title}" secara permanen dari database SQLite?`,
      action: () => {
        this.auto.deleteArticle(art.id).subscribe({
          next: () => {
            this.notify('ok', 'Artikel dihapus dari SQLite.');
            this.loadDbArticles();
            this.auto.getAnalytics().subscribe({ next: (a) => this.analytics.set(a) });
          },
          error: (err) => this.notify('err', err?.error?.detail || 'Gagal menghapus artikel.'),
        });
      },
    });
  }

  // ---------- Alerts & Notifications Actions ----------

  createAlert(): void {
    const kw = this.newAlertKeyword().trim();
    if (kw.length < 2) return;
    this.auto.addAlert(kw, this.newAlertChannel()).subscribe({
      next: () => {
        this.newAlertKeyword.set('');
        this.notify('ok', `Keyword alert "${kw}" ditambahkan.`);
        this.loadAlertsData();
      },
      error: (err) => this.notify('err', err?.error?.detail || 'Gagal menambah keyword alert.'),
    });
  }

  removeAlert(rule: AlertRule): void {
    this.auto.deleteAlert(rule.id).subscribe({
      next: () => {
        this.alerts.update((list) => list.filter((r) => r.id !== rule.id));
        this.notify('ok', `Aturan "${rule.keyword}" dihapus.`);
      },
      error: () => this.notify('err', 'Gagal menghapus aturan alert.'),
    });
  }

  sendDigestTest(): void {
    this.busyMessage.set('Mengirim digest notifikasi...');
    this.auto
      .sendTestNotification({
        subject: this.testSubject().trim() || '[Berita Kini] Digest',
        message: this.testMessage().trim(),
        attachExcel: this.testAttachExcel(),
        sendDigestTopNews: true,
      })
      .pipe(finalize(() => this.busyMessage.set(null)))
      .subscribe({
        next: () => {
          this.notify('ok', 'Notifikasi dikirim / dicatat ke output/notification_log.txt.');
          this.loadAlertsData();
        },
        error: () => this.notify('err', 'Gagal mengirim notifikasi.'),
      });
  }

  formatBytes(bytes: number | undefined): string {
    if (!bytes) return '0 B';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  sentimentColor(label: string): string {
    if (label === 'Positif') return '#16a34a';
    if (label === 'Negatif') return '#dc2626';
    return '#64748b';
  }
}
