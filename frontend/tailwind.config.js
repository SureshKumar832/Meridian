/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter"', 'system-ui', '-apple-system', 'sans-serif'],
        display: ['"Instrument Sans"', '"Inter"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        canvas: {
          light: '#F6F6F3',
          dark: '#0D0D0D',
        },
        surface: {
          light: '#FFFFFF',
          dark: '#151515',
        },
        subtle: {
          light: '#EFEFEB',
          dark: '#1D1D1D',
        },
        ink: {
          DEFAULT: '#121210',
          muted: '#66665F',
          faint: '#9A9A92',
        },
        line: {
          light: '#E3E3DD',
          dark: '#262626',
        },
        brand: {
          DEFAULT: '#E5482B',
          hover: '#CF3D22',
          soft: 'rgba(229, 72, 43, 0.1)',
          dark: '#F25C3E',
        },
      },
      boxShadow: {
        card: '0 1px 2px rgba(0, 0, 0, 0.04), 0 0 0 1px rgba(0, 0, 0, 0.03)',
        composer: '0 2px 6px rgba(0, 0, 0, 0.04), 0 16px 36px -18px rgba(0, 0, 0, 0.10)',
        'composer-dark': '0 0 0 1px rgba(255, 255, 255, 0.06), 0 20px 44px -20px rgba(0, 0, 0, 0.75)',
      },
    },
  },
  plugins: [],
};
