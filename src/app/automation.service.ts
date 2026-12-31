import { Injectable, PLATFORM_ID, inject } from '@angular/core';
import { isPlatformBrowser } from '@angular/common';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../environments/environment';
import { Article } from './news.service';

export const API_BASE_URL = environment.apiBaseUrl;
export const ADMIN_KEY_STORAGE = 'berita_kini_admin_key';

export interface PipelineProgressStatus {
  running: boolean;
  job_id: string;
  step_index: number;
  total_steps: number;
  step_label: string;
  progress_pct: number;
  started_at: string;
  finished_at: string;
  last_status: string;
  last_error: string;
  last_result: any;
}

export interface IntegrationStatus {
  gemini_configured: boolean;
  gemini_model: string;
  sheets_configured: boolean;
  google_sheet_name: string;
  smtp_configured: boolean;
  telegram_configured: boolean;
  scrape_interval_minutes: number;
  admin_auth_configured?: boolean;
}

export interface OcrEngineStatus {
  tesseract_available: boolean;
  tesseract_path: string;
  tesseract_languages: string[];
  gemini_configured: boolean;
  gemini_model: string;
}

export interface AnalyticsResponse {
  totals: {
    articles: number;
    sources: number;
    categories: number;
    comments: number;
    ocr_results: number;
    subscribers: number;
    alert_rules: number;
    notifications: number;
    bookmarked: number;
    total_views: number;
  };
  by_category: Array<{ slug: string; name: string; color: string; count: number }>;
  by_source: Array<{ name: string; count: number }>;
  by_sentiment: Array<{ label: string; count: number }>;
  by_date: Array<{ date: string; count: number }>;
  top_keywords: Array<{ keyword: string; count: number }>;
  join_preview: Array<{
    id: string;
    title: string;
    category_name: string;
    source_name: string;
    sentiment: string;
    view_count: number;
    is_bookmarked: number;
    total_comments: number;
    display_date: string;
  }>;
  files: Record<string, { exists: boolean; size: number }>;
  integrations: IntegrationStatus;
  ocr_engine: OcrEngineStatus;
}

export interface OcrSampleItem {
  filename: string;
  size: number;
  url: string;
}

export interface OcrAnalysisResult {
  id?: number;
  filename: string;
  mode: string;
  ocr_available?: boolean;
  ocr_error?: string;
  ocr_text: string;
  ocr_clean_text?: string;
  ocr_readable_count?: number;
  ocr_confidence: number;
  ocr_word_count: number;
  ocr_lang?: string;
  vlm_available?: boolean;
  vlm_error?: string;
  vlm_text: string;
  corrected_text: string;
  headline: string;
  summary: string;
  category: string;
  sentiment: string;
  image_type?: string;
  severity?: string;
  location_hint?: string;
  impacts?: string[];
  recommendations?: string[];
  entities: string[];
  keywords: string[];
  comparison_notes: string;
  model_used: string;
  related_articles?: Article[];
  created_at?: string;
}

export interface AlertRule {
  id: number;
  keyword: string;
  channel: string;
  is_active: number;
  source: string;
  created_at: string;
}

export interface ScrapeLog {
  id: number;
  trigger_type: string;
  raw_count: number;
  processed_count: number;
  new_inserted: number;
  alerts_triggered: number;
  sheets_synced: number;
  status: string;
  message: string;
  duration_sec: number;
  created_at: string;
}

export interface NotificationLog {
  id: number;
  channel: string;
  recipient: string;
  subject: string;
  message: string;
  status: string;
  trigger_event: string;
  created_at: string;
}

@Injectable({ providedIn: 'root' })
export class AutomationService {
  private readonly http = inject(HttpClient);
  private readonly platformId = inject(PLATFORM_ID);
  readonly baseUrl = API_BASE_URL;

  getAdminKey(): string {
    if (!isPlatformBrowser(this.platformId)) return '';
    return sessionStorage.getItem(ADMIN_KEY_STORAGE) || '';
  }

  setAdminKey(key: string): void {
    if (!isPlatformBrowser(this.platformId)) return;
    const clean = (key || '').trim();
    if (clean) sessionStorage.setItem(ADMIN_KEY_STORAGE, clean);
    else sessionStorage.removeItem(ADMIN_KEY_STORAGE);
  }

  clearAdminKey(): void {
    if (!isPlatformBrowser(this.platformId)) return;
    sessionStorage.removeItem(ADMIN_KEY_STORAGE);
  }

  private adminHeaders(): HttpHeaders {
    const key = this.getAdminKey();
    return key ? new HttpHeaders({ 'X-Admin-Key': key }) : new HttpHeaders();
  }

  verifyAdminKey(key?: string): Observable<{ authenticated: boolean }> {
    const headers = key ? new HttpHeaders({ 'X-Admin-Key': key.trim() }) : this.adminHeaders();
    return this.http.get<{ authenticated: boolean }>(`${this.baseUrl}/admin/verify`, { headers });
  }

  getHealth(): Observable<any> {
    return this.http.get(`${this.baseUrl}/health`);
  }

  getAnalytics(): Observable<AnalyticsResponse> {
    return this.http.get<AnalyticsResponse>(`${this.baseUrl}/analytics`);
  }

  getCategories(): Observable<Array<{ slug: string; name: string; color: string }>> {
    return this.http.get<Array<{ slug: string; name: string; color: string }>>(`${this.baseUrl}/categories`);
  }

  // Pipeline & Modules
  runPipeline(options: {
    limitPerSource?: number;
    keywordFilter?: string;
    syncSheets?: boolean;
    sendNotification?: boolean;
  }): Observable<any> {
    return this.http.post(`${this.baseUrl}/pipeline/run`, options, { headers: this.adminHeaders() });
  }

  startPipelineAsync(options: {
    limitPerSource?: number;
    keywordFilter?: string;
    syncSheets?: boolean;
    sendNotification?: boolean;
  }): Observable<{ job_id: string; status: string }> {
    return this.http.post<{ job_id: string; status: string }>(`${this.baseUrl}/pipeline/start`, options, {
      headers: this.adminHeaders(),
    });
  }

  getPipelineStatus(): Observable<PipelineProgressStatus> {
    return this.http.get<PipelineProgressStatus>(`${this.baseUrl}/pipeline/status`);
  }

  getPagedArticles(params: {
    category?: string;
    search?: string;
    limit: number;
    offset: number;
  }): Observable<{ total: number; items: Article[] }> {
    const qs = new URLSearchParams();
    if (params.category && params.category !== 'all') qs.set('category', params.category);
    if (params.search?.trim()) qs.set('search', params.search.trim());
    qs.set('limit', String(params.limit));
    qs.set('offset', String(params.offset));
    return this.http.get<{ total: number; items: Article[] }>(`${this.baseUrl}/articles?${qs.toString()}`);
  }

  verifyBackup(): Observable<{ valid: boolean; files_in_zip?: number; articles_in_backup?: number; error?: string }> {
    return this.http.post<{ valid: boolean; files_in_zip?: number; articles_in_backup?: number; error?: string }>(
      `${this.baseUrl}/backup/verify`,
      {},
      { headers: this.adminHeaders() }
    );
  }

  getPipelineLogs(): Observable<ScrapeLog[]> {
    return this.http.get<ScrapeLog[]>(`${this.baseUrl}/pipeline/logs`);
  }

  generateExcel(): Observable<any> {
    return this.http.post(`${this.baseUrl}/excel/generate`, {}, { headers: this.adminHeaders() });
  }

  readExcel(): Observable<any> {
    return this.http.get(`${this.baseUrl}/excel/read`);
  }

  getSheetsStatus(): Observable<any> {
    return this.http.get(`${this.baseUrl}/sheets/status`);
  }

  syncGoogleSheets(): Observable<any> {
    return this.http.post(`${this.baseUrl}/sheets/sync`, {}, { headers: this.adminHeaders() });
  }

  runBackup(): Observable<any> {
    return this.http.post(`${this.baseUrl}/backup/run`, {}, { headers: this.adminHeaders() });
  }

  getBackupHistory(): Observable<Array<{ filename: string; size: number; created_at: string }>> {
    return this.http.get<Array<{ filename: string; size: number; created_at: string }>>(`${this.baseUrl}/backup/history`, {
      headers: this.adminHeaders(),
    });
  }

  anonymizePii(): Observable<{ subscribers_removed: number; notification_rows_redacted: number }> {
    return this.http.post<{ subscribers_removed: number; notification_rows_redacted: number }>(
      `${this.baseUrl}/admin/anonymize-pii`,
      {},
      { headers: this.adminHeaders() }
    );
  }

  downloadArtifactBlob(artifact: 'excel' | 'raw-csv' | 'processed-csv' | 'ocr-txt' | 'notification-log' | 'backup-zip' | 'backup-db'): Observable<Blob> {
    return this.http.get(`${this.baseUrl}/downloads/${artifact}`, {
      headers: this.adminHeaders(),
      responseType: 'blob',
    });
  }

  downloadUrl(artifact: 'excel' | 'raw-csv' | 'processed-csv' | 'ocr-txt' | 'notification-log' | 'backup-zip' | 'backup-db'): string {
    return `${this.baseUrl}/downloads/${artifact}`;
  }

  // Articles CRUD
  createArticle(payload: {
    title: string;
    link: string;
    contentSnippet: string;
    categorySlug: string;
    sourceName?: string;
    author?: string;
    imageUrl?: string;
  }): Observable<Article> {
    return this.http.post<Article>(`${this.baseUrl}/articles`, payload, { headers: this.adminHeaders() });
  }

  updateArticle(id: string, payload: Partial<{
    title: string;
    contentSnippet: string;
    categorySlug: string;
    isBookmarked: boolean;
    sentiment: string;
    tags: string[];
  }>): Observable<Article> {
    return this.http.put<Article>(`${this.baseUrl}/articles/${id}`, payload, { headers: this.adminHeaders() });
  }

  deleteArticle(id: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}/articles/${id}`, { headers: this.adminHeaders() });
  }

  summarizeArticle(id: string): Observable<{ article: Article; ai: any }> {
    return this.http.post<{ article: Article; ai: any }>(
      `${this.baseUrl}/articles/${id}/summarize`,
      {},
      { headers: this.adminHeaders() }
    );
  }

  // Subscribers, Help & Alerts
  subscribeEmail(
    email: string,
    name = 'Pembaca',
    categories: string[] = [],
    keywords: string[] = []
  ): Observable<any> {
    return this.http.post(`${this.baseUrl}/subscribers`, { email, name, categories, keywords });
  }

  getSubscribers(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/subscribers`, { headers: this.adminHeaders() });
  }

  submitHelpMessage(payload: { section: string; name: string; email: string; message: string }): Observable<any> {
    return this.http.post(`${this.baseUrl}/help/submit`, payload);
  }

  getAlerts(): Observable<AlertRule[]> {
    return this.http.get<AlertRule[]>(`${this.baseUrl}/alerts`);
  }

  addAlert(keyword: string, channel = 'log'): Observable<AlertRule> {
    return this.http.post<AlertRule>(`${this.baseUrl}/alerts`, { keyword, channel }, { headers: this.adminHeaders() });
  }

  deleteAlert(id: number): Observable<any> {
    return this.http.delete(`${this.baseUrl}/alerts/${id}`, { headers: this.adminHeaders() });
  }

  sendTestNotification(payload: { subject: string; message: string; attachExcel: boolean; sendDigestTopNews: boolean }): Observable<any> {
    return this.http.post(`${this.baseUrl}/notifications/test`, payload, { headers: this.adminHeaders() });
  }

  getNotificationLogs(): Observable<{ rows: NotificationLog[]; log_file_tail: string }> {
    return this.http.get<{ rows: NotificationLog[]; log_file_tail: string }>(`${this.baseUrl}/notifications/logs`, {
      headers: this.adminHeaders(),
    });
  }

  // Hybrid OCR + Gemini VLM
  getOcrStatus(): Observable<{ engine: OcrEngineStatus; samples: OcrSampleItem[]; output_tail: string }> {
    return this.http.get<{ engine: OcrEngineStatus; samples: OcrSampleItem[]; output_tail: string }>(`${this.baseUrl}/ocr/status`);
  }

  getOcrHistory(): Observable<OcrAnalysisResult[]> {
    return this.http.get<OcrAnalysisResult[]>(`${this.baseUrl}/ocr/history`);
  }

  runSampleOcr(filename: string, mode: 'ocr_only' | 'ocr_llm' | 'hybrid_compare'): Observable<OcrAnalysisResult> {
    return this.http.post<OcrAnalysisResult>(
      `${this.baseUrl}/ocr/sample`,
      { filename, mode },
      { headers: this.adminHeaders() }
    );
  }

  analyzeUploadedImage(file: File, mode: 'ocr_only' | 'ocr_llm' | 'hybrid_compare'): Observable<OcrAnalysisResult> {
    const form = new FormData();
    form.append('file', file);
    form.append('mode', mode);
    return this.http.post<OcrAnalysisResult>(`${this.baseUrl}/ocr/analyze`, form, {
      headers: this.adminHeaders(),
    });
  }

  sampleImageUrl(filename: string): string {
    return `${this.baseUrl}/ocr/samples/${filename}`;
  }
}
