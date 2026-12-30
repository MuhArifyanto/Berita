import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () => import('./home/home').then((m) => m.HomeComponent),
  },
  {
    path: 'berita/:id',
    loadComponent: () => import('./news-detail/news-detail').then((m) => m.NewsDetailComponent),
  },
  {
    path: 'kategori/:slug',
    loadComponent: () => import('./category/category').then((m) => m.CategoryComponent),
  },
  {
    path: 'studio',
    loadComponent: () => import('./studio/studio').then((m) => m.StudioComponent),
  },
  {
    path: 'langganan',
    loadComponent: () => import('./subscribe/subscribe').then((m) => m.SubscribeComponent),
  },
  {
    path: 'bantuan/:id',
    loadComponent: () => import('./help/help').then((m) => m.HelpComponent),
  },
  {
    path: '**',
    redirectTo: '',
  },
];
