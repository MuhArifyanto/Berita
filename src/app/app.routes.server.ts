import { RenderMode, ServerRoute } from '@angular/ssr';

export const serverRoutes: ServerRoute[] = [
  {
    path: 'berita/:id',
    renderMode: RenderMode.Server,
  },
  {
    path: 'bantuan/:id',
    renderMode: RenderMode.Server,
  },
  {
    path: 'kategori/:slug',
    renderMode: RenderMode.Server,
  },
  {
    path: 'studio',
    renderMode: RenderMode.Client,
  },
  {
    path: 'langganan',
    renderMode: RenderMode.Client,
  },
  {
    path: '**',
    renderMode: RenderMode.Prerender,
  },
];
