# Vuexy Next.js Component & Styling Catalog (Scoped Reference)

## Table of Contents
1. [Tailwind Logical Properties Cheat-Sheet](#1-tailwind-logical-properties-cheat-sheet)
2. [MUI v6 Theme Tokens (`sx`)](#2-mui-v6-theme-tokens-sx)
3. [Core Primitives & Icons](#3-core-primitives--icons)
4. [Dynamic Chart Imports](#4-dynamic-chart-imports)

## 1. Tailwind Logical Properties Cheat-Sheet
- `is-full` -> `inline-size: 100%` | `bs-full` -> `block-size: 100%`
- `pbe-0` / `pbs-4` -> `padding-block-end` / `padding-block-start`
- `pli-6` / `plb-2` -> `padding-inline` / `padding-block`
- `mbe-4` / `mie-2` / `mis-2` -> `margin-block-end` / `margin-inline-end` / `margin-inline-start`
- Conditional classes: `classnames('tabler-chevron-up', isNeg ? 'text-error' : 'text-success')`

## 2. MUI v6 Theme Tokens (`sx`)
- Text: `sx={{ color: 'text.primary' }}`, `'text.secondary'`, `'text.disabled'`
- Surfaces & borders: `sx={{ bgcolor: 'background.paper', borderColor: 'divider' }}`
- Responsive padding: `sx={{ px: { xs: 2, md: 6, lg: 8 } }}`

## 3. Core Primitives & Icons
- Icons: `<i className='tabler-{icon-name} text-[22px]' />`
- Avatars & Menus: `CustomAvatar`, `OptionMenu` from `@core/components/`
- Shared types: `ThemeColor`, `SystemMode` from `@core/types`

## 4. Dynamic Chart Imports
```tsx
import dynamic from 'next/dynamic'
const AppReactApexCharts = dynamic(() => import('@/libs/styles/AppReactApexCharts'), { ssr: false })
```
