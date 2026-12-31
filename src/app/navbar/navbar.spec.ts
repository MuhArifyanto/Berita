import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { of } from 'rxjs';
import { vi } from 'vitest';
import { NavbarComponent } from './navbar';
import { NewsService } from '../news.service';

@Component({ standalone: true, template: '<p>Dummy Route</p>' })
class DummyRouteComponent {}

describe('NavbarComponent categories', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [NavbarComponent],
      providers: [
        provideRouter([
          { path: '', component: DummyRouteComponent },
          { path: 'kategori/:slug', component: DummyRouteComponent },
          { path: 'berita/:id', component: DummyRouteComponent },
          { path: 'studio', component: DummyRouteComponent },
          { path: 'langganan', component: DummyRouteComponent },
        ]),
        provideHttpClient(),
        provideHttpClientTesting(),
        {
          provide: NewsService,
          useValue: {
            getLatestNews: vi.fn().mockReturnValue(of([])),
            searchNews: vi.fn().mockReturnValue(of([])),
          },
        },
      ],
    }).compileComponents();
  });

  it('merender href asli /kategori/:slug untuk semua kategori dan berpindah saat diklik', async () => {
    const fixture = TestBed.createComponent(NavbarComponent);
    const router = TestBed.inject(Router);
    fixture.detectChanges();
    await fixture.whenStable();

    const links = Array.from(
      fixture.nativeElement.querySelectorAll('.header__cats .nav__link')
    ) as HTMLAnchorElement[];
    // Beranda + 10 kategori bencana alam
    expect(links.length).toBe(11);

    const banjir = links.find((a) => a.textContent?.trim() === 'Banjir')!;
    expect(banjir).toBeTruthy();
    expect(banjir.getAttribute('href')).toBe('/kategori/banjir');

    banjir.click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(router.url).toBe('/kategori/banjir');
    expect(banjir.classList.contains('nav__link--active')).toBe(true);

    const gempa = links.find((a) => a.textContent?.trim() === 'Gempa Bumi')!;
    expect(gempa.getAttribute('href')).toBe('/kategori/gempa-bumi');
    gempa.click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(router.url).toBe('/kategori/gempa-bumi');
    expect(gempa.classList.contains('nav__link--active')).toBe(true);
    expect(banjir.classList.contains('nav__link--active')).toBe(false);
  });
});
