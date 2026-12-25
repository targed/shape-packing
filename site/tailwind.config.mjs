import typography from '@tailwindcss/typography';

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./src/**/*.{astro,html,js,jsx,md,mdx,ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        canvas: '#f6f8fb',
        surface: {
          DEFAULT: '#ffffff',
          elevated: '#edf1f7',
          hover: '#e2e8f0',
        },
        ink: {
          DEFAULT: '#0f172a',
          secondary: '#475569',
          muted: '#5b6678',
        },
        blueprint: {
          DEFAULT: '#1d4ed8',
          light: '#2563eb',
          dark: '#1e40af',
        },
        cadmium: {
          DEFAULT: '#a16207',
          light: '#b45309',
          dark: '#854d0e',
        },
        verify: {
          DEFAULT: '#047857',
          light: '#059669',
        },
        frontier: {
          DEFAULT: '#4338ca',
          light: '#4f46e5',
        },
        hairline: 'rgba(15, 23, 42, 0.10)',
      },
      fontFamily: {
        display: ['"Newsreader"', 'Georgia', 'serif'],
        sans: ['"IBM Plex Sans"', 'system-ui', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'monospace'],
      },
      borderRadius: {
        sm: '4px',
        md: '6px',
        lg: '8px',
        xl: '12px',
      },
    },
  },
  plugins: [typography],
};
