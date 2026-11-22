# Scientific Research Copilot — Web

Next.js (App Router, TypeScript strict) frontend for the FastAPI backend.

Stack: Tailwind CSS v4, shadcn/ui (Base UI primitives), TanStack Query, React Hook Form + Zod, Recharts, lucide-react.

## Scripts

| Script | Purpose |
| --- | --- |
| `npm run dev` | Dev server on http://localhost:3000 |
| `npm run build` / `npm start` | Production build (`output: "standalone"`) / serve |
| `npm run lint` | ESLint |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run gen:api` | Regenerate `src/lib/api/schema.d.ts` from `../../docs/api/openapi.json` |

Configuration: copy `.env.example` to `.env.local`; `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) is the backend URL as seen by the browser and is inlined at build time.

## Structure

```
src/app/layout.tsx              root layout (fonts, providers)
src/app/(routes)/               sidebar shell + pages: / (dashboard), discover, library, analyze, lab
src/components/layout|shared    shell, page header, states, badges, dialogs, select wrapper
src/components/{dashboard,discover,library,analyze,lab}   feature components
src/components/ui               shadcn/ui components
src/lib/api/                    schema.d.ts (generated), client.ts (fetch + ApiError), types.ts, hooks/*
src/lib/utils/                  formatting + chart palette helpers
```

## Docker

```
docker build --target dev  -t src-web:dev  .   # next dev on 0.0.0.0:3000 (mount the source for HMR)
docker build --target prod -t src-web:prod --build-arg NEXT_PUBLIC_API_URL=http://localhost:8000 .
```
