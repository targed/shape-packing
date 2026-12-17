import typography from '@tailwindcss/typography';

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./src/**/*.{astro,html,js,jsx,md,mdx,ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        canvas: '#f7f6f2',
        surface: {
          DEFAULT: '#ffffff',
          elevated: '#efede7',
          hover: '#e6e3db',
        },
        ink: {
          DEFAULT: '#111315',
          secondary: '#4b525c',
          muted: '#6b7280',
        },
        blueprint: {
          DEFAULT: '#1d4ed8',
          light: '#2563eb',
          dark: '#1e40af',
        },
        cadmium: {
          DEFAULT: '#b45309',
          light: '#d97706',
          dark: '#92400e',
        },
        verify: {
          DEFAULT: '#047857',
          light: '#059669',
        },
        hairline: 'rgba(17, 19, 21, 0.12)',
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
