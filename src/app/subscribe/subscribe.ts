import { CommonModule } from '@angular/common';
import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { finalize } from 'rxjs';
import { AutomationService } from '../automation.service';
import { NavbarComponent } from '../navbar/navbar';

@Component({
  selector: 'app-subscribe',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink, NavbarComponent],
  templateUrl: './subscribe.html',
  styleUrl: './subscribe.css',
})
export class SubscribeComponent implements OnInit {
  private readonly auto = inject(AutomationService);

  readonly categories = signal<Array<{ slug: string; name: string; color: string }>>([]);
  readonly name = signal('');
  readonly email = signal('');
  readonly selectedCategories = signal<string[]>([]);
  readonly keywordsText = signal('');
  readonly submitting = signal(false);
  readonly errorMsg = signal<string | null>(null);
  readonly successData = signal<{ message: string; category_names: string[]; keywords: string[]; email: string } | null>(null);

  ngOnInit(): void {
    this.auto.getCategories().subscribe({
      next: (cats) => this.categories.set(cats),
      error: () => {
        this.categories.set([
          { slug: 'banjir', name: 'Banjir', color: '#2563eb' },
          { slug: 'gempa-bumi', name: 'Gempa Bumi', color: '#dc2626' },
          { slug: 'tanah-longsor', name: 'Tanah Longsor', color: '#b45309' },
          { slug: 'tsunami', name: 'Tsunami', color: '#0369a1' },
          { slug: 'erupsi-gunung-api', name: 'Erupsi Gunung', color: '#ea580c' },
          { slug: 'puting-beliung', name: 'Puting Beliung', color: '#4f46e5' },
          { slug: 'kebakaran-hutan', name: 'Karhutla', color: '#b91c1c' },
          { slug: 'kekeringan', name: 'Kekeringan', color: '#ca8a04' },
          { slug: 'bencana-umum', name: 'Bencana Umum', color: '#0f766e' },
        ]);
      },
    });
  }

  isSelected(slug: string): boolean {
    return this.selectedCategories().includes(slug);
  }

  toggleCategory(slug: string): void {
    this.selectedCategories.update((list) =>
      list.includes(slug) ? list.filter((s) => s !== slug) : [...list, slug]
    );
  }

  clearCategories(): void {
    this.selectedCategories.set([]);
  }

  submit(event: Event): void {
    event.preventDefault();
    const email = this.email().trim();
    if (!email || !email.includes('@')) {
      this.errorMsg.set('Masukkan alamat email yang valid.');
      return;
    }
    const keywords = this.keywordsText()
      .split(',')
      .map((k) => k.trim())
      .filter((k) => k.length >= 2)
      .slice(0, 10);

    this.submitting.set(true);
    this.errorMsg.set(null);
    this.successData.set(null);

    this.auto
      .subscribeEmail(email, this.name().trim() || 'Pembaca', this.selectedCategories(), keywords)
      .pipe(finalize(() => this.submitting.set(false)))
      .subscribe({
        next: (res) => {
          this.successData.set({
            message: res.message || 'Berhasil berlangganan!',
            category_names: res.subscriber?.category_names || [],
            keywords: res.subscriber?.keywords || [],
            email: res.subscriber?.email || email,
          });
          this.name.set('');
          this.email.set('');
          this.selectedCategories.set([]);
          this.keywordsText.set('');
        },
        error: (err) => {
          this.errorMsg.set(err?.error?.detail || 'Gagal mendaftar. Pastikan backend Python berjalan.');
        },
      });
  }
}
