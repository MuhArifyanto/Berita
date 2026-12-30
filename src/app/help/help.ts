import { Component, signal, inject, OnInit, PLATFORM_ID } from '@angular/core';
import { CommonModule, isPlatformBrowser } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { NavbarComponent } from '../navbar/navbar';
import { AutomationService } from '../automation.service';

type HelpSection = 'kontak' | 'laporan' | 'kebijakan';

@Component({
  selector: 'app-help',
  standalone: true,
  imports: [CommonModule, RouterLink, NavbarComponent],
  templateUrl: './help.html',
  styleUrl: './help.css',
})
export class HelpComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly auto = inject(AutomationService);
  private readonly platformId = inject(PLATFORM_ID);

  readonly year = new Date().getFullYear();
  readonly currentSection = signal<HelpSection>('kontak');
  readonly feedbackMsg = signal<string | null>(null);
  readonly submitting = signal(false);

  readonly footerExplore = [
    { label: 'Beranda', link: '/' },
    { label: 'Kesehatan', link: '/kategori/kesehatan' },
    { label: 'Otomotif', link: '/kategori/otomotif' },
    { label: 'Politik', link: '/kategori/politik' },
    { label: 'Olahraga', link: '/kategori/olahraga' },
    { label: 'Nasional', link: '/kategori/nasional' },
    { label: 'Internasional', link: '/kategori/internasional' },
  ];

  readonly footerHelp = [
    { label: 'Kontak Kami', link: '/bantuan/kontak' },
    { label: 'Laporan Pembajakan', link: '/bantuan/laporan' },
    { label: 'Kebijakan', link: '/bantuan/kebijakan' }
  ];

  ngOnInit(): void {
    this.route.paramMap.subscribe(params => {
      const id = params.get('id');
      if (id === 'kontak' || id === 'laporan' || id === 'kebijakan') {
        this.currentSection.set(id);
      } else {
        // Default
        this.currentSection.set('kontak');
      }
      if (isPlatformBrowser(this.platformId)) {
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
      this.feedbackMsg.set(null);
    });
  }

  submitAction(event: Event) {
    event.preventDefault();
    const form = event.target as HTMLFormElement;
    const inputs = Array.from(form.querySelectorAll('input, textarea')) as Array<HTMLInputElement | HTMLTextAreaElement>;
    const name = inputs[0]?.value?.trim() || 'Pembaca';
    const email = inputs[1]?.value?.trim() || 'pembaca@example.com';
    const message = inputs.slice(2).map((el) => el.value.trim()).filter(Boolean).join('\n') || 'Pesan bantuan';

    this.submitting.set(true);
    this.auto.submitHelpMessage({ section: this.currentSection(), name, email, message }).subscribe({
      next: (res) => {
        this.feedbackMsg.set(res.message || 'Pesan Anda berhasil dikirim & dicatat di log notifikasi.');
        form.reset();
        this.submitting.set(false);
      },
      error: () => {
        this.feedbackMsg.set('Terima kasih, pesan diterima (mode lokal — jalankan py main.py --serve agar tersimpan ke log).');
        this.submitting.set(false);
      },
    });
  }
}
