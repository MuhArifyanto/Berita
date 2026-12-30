import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ADMIN_KEY_STORAGE, AutomationService } from './automation.service';
import { NewsService } from './news.service';

describe('AutomationService & NewsService', () => {
  let auto: AutomationService;
  let news: NewsService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    auto = TestBed.inject(AutomationService);
    news = TestBed.inject(NewsService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    sessionStorage.clear();
  });

  it('stores and clears admin key strictly in sessionStorage', () => {
    expect(auto.getAdminKey()).toBe('');
    auto.setAdminKey('  demo-admin-key-123  ');
    expect(sessionStorage.getItem(ADMIN_KEY_STORAGE)).toBe('demo-admin-key-123');
    auto.clearAdminKey();
    expect(auto.getAdminKey()).toBe('');
  });

  it('sends X-Admin-Key header on protected pipeline start endpoint', () => {
    auto.setAdminKey('secret-key-xyz');
    auto.startPipelineAsync({ limitPerSource: 5 }).subscribe();
    const req = httpMock.expectOne(`${auto.baseUrl}/pipeline/start`);
    expect(req.request.method).toBe('POST');
    expect(req.request.headers.get('X-Admin-Key')).toBe('secret-key-xyz');
    req.flush({ job_id: 'abc', status: 'running' });
  });

  it('downloads artifacts as blob with X-Admin-Key header instead of URL token', () => {
    auto.setAdminKey('secret-key-blob');
    auto.downloadArtifactBlob('excel').subscribe();
    const req = httpMock.expectOne(`${auto.baseUrl}/downloads/excel`);
    expect(req.request.responseType).toBe('blob');
    expect(req.request.headers.get('X-Admin-Key')).toBe('secret-key-blob');
    expect(req.request.url).not.toContain('secret-key-blob');
    req.flush(new Blob(['xlsx']));
  });

  it('calls backend /articles for searchNews with query parameter', () => {
    news.searchNews('BMKG').subscribe((items) => {
      expect(items.length).toBe(1);
      expect(items[0].title).toContain('BMKG');
    });
    const req = httpMock.expectOne((r) => r.url.startsWith(`${auto.baseUrl}/articles`) && r.url.includes('search=BMKG'));
    expect(req.request.method).toBe('GET');
    req.flush({
      total: 1,
      items: [
        {
          id: 'a1',
          title: 'BMKG Peringatan Cuaca',
          link: 'https://example.com/1',
          contentSnippet: 'Waspada hujan',
          isoDate: '2026-12-29T08:00:00Z',
          image: { small: '', large: '' },
          excerpt: 'Waspada hujan',
          category: 'Nasional',
          date: '29 Desember 2026',
          author: 'Antara',
          readTime: 1,
          tags: ['Nasional'],
        },
      ],
    });
  });

  it('sends X-Admin-Key on deleteComment', () => {
    auto.setAdminKey('comment-admin-key');
    news.deleteComment(42).subscribe();
    const req = httpMock.expectOne(`${auto.baseUrl}/comments/42`);
    expect(req.request.method).toBe('DELETE');
    expect(req.request.headers.get('X-Admin-Key')).toBe('comment-admin-key');
    req.flush({ deleted: true, id: 42 });
  });
});
