import { useState } from 'react'
import { Avatar } from './ui'

const C = {
  ink: '#1e1b4b',
  body: '#3f3d56',
  muted: '#8a88a0',
  accent: '#5b43e6',
  accentHover: '#4c36d4',
  softHover: '#f6f4fd',
  white: '#ffffff',
}

const FADE_MASK =
  'linear-gradient(to right, transparent 0%, rgba(0,0,0,0.6) 40%, #000 100%)'

const EXTRA_CSS = `
  .banner-input::placeholder { color: ${C.muted}; opacity: 1; }
  .banner-moon:hover { background: ${C.softHover}; }
  .banner-go:hover { background: ${C.accentHover}; }
  .banner-go, .banner-moon { transition: background 150ms ease; }
`

const SearchIcon = () => (
  <svg
    width="18"
    height="18"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <circle cx="11" cy="11" r="7" />
    <path d="M21 21l-4.35-4.35" />
  </svg>
)

const ArrowIcon = () => (
  <svg
    width="18"
    height="18"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M5 12h14" />
    <path d="M13 6l6 6-6 6" />
  </svg>
)

const MoonIcon = () => (
  <svg
    width="18"
    height="18"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
  </svg>
)

/**
 * Welcome hero used by the admin screens.
 *
 * The search box can be controlled (`searchValue` + `onSearchChange`) or left
 * uncontrolled. `onSearch` fires on Enter / button click.
 */
export default function WelcomeBanner({
  name = 'Mesned',
  role = 'Administrateur',
  imageUrl = '',
  subtitle = 'Explorez, posez vos questions et trouvez rapidement les informations dans les documents de l’Université.',
  searchPlaceholder = 'Rechercher dans les documents…',
  searchValue,
  onSearchChange,
  onSearch,
  onThemeToggle,
  showSearch = true,
  showIdentity = true,
}) {
  const [internalSearch, setInternalSearch] = useState('')
  const value = searchValue !== undefined ? searchValue : internalSearch
  const firstName = (name || '').trim().split(/\s+/)[0] || 'Mesned'

  function handleSearchChange(event) {
    const next = event.target.value
    if (onSearchChange) onSearchChange(next)
    else setInternalSearch(next)
  }

  function handleSubmit() {
    if (onSearch) onSearch(value)
  }

  return (
    <div
      className="relative overflow-hidden px-5 pb-16 pt-16 sm:px-10 sm:pb-20 sm:pt-8"
      style={{
        minHeight: 170,
        fontFamily: "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif",
      }}
    >
      <style>{EXTRA_CSS}</style>

      {/* Background: lavender wash with soft glows and a light sweep */}
      <svg
        className="absolute inset-0 h-full w-full"
        style={{ zIndex: 0 }}
        viewBox="0 0 846 170"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="wb-base" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#e6e0fa" />
            <stop offset="0.5" stopColor="#f4f1fd" />
            <stop offset="1" stopColor="#e8e3fb" />
          </linearGradient>
          <radialGradient id="wb-glow-left" cx="0.1" cy="0.05" r="0.6">
            <stop offset="0" stopColor="#cdc2f6" stopOpacity="0.75" />
            <stop offset="1" stopColor="#cdc2f6" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="wb-glow-right" cx="0.92" cy="0.9" r="0.6">
            <stop offset="0" stopColor="#d6cdf8" stopOpacity="0.85" />
            <stop offset="1" stopColor="#d6cdf8" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="wb-light" cx="0.6" cy="0.15" r="0.55">
            <stop offset="0" stopColor="#ffffff" stopOpacity="0.95" />
            <stop offset="1" stopColor="#ffffff" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="wb-sweep" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#ffffff" stopOpacity="0.9" />
            <stop offset="1" stopColor="#ffffff" stopOpacity="0.1" />
          </linearGradient>
          <filter id="wb-soft" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="10" />
          </filter>
        </defs>

        <rect width="846" height="170" fill="url(#wb-base)" />
        <rect width="846" height="170" fill="url(#wb-glow-left)" />
        <rect width="846" height="170" fill="url(#wb-glow-right)" />
        <rect width="846" height="170" fill="url(#wb-light)" />

        <path
          d="M560 -10 C450 30 360 110 300 190 L846 190 L846 -10 Z"
          fill="url(#wb-sweep)"
          filter="url(#wb-soft)"
          opacity="0.7"
        />
        <path
          d="M560 0 C450 35 365 110 305 175"
          fill="none"
          stroke="#ffffff"
          strokeOpacity="0.7"
          strokeWidth="1.2"
        />
      </svg>

      {/* Campus image: faded on the left, opaque on the right */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute right-0 top-0 h-full w-2/3 overflow-hidden opacity-30 sm:w-[55%] sm:opacity-100"
        style={{
          zIndex: 1,
          backgroundImage: imageUrl ? `url("${imageUrl}")` : 'none',
          backgroundPosition: 'center',
          backgroundSize: 'cover',
          backgroundRepeat: 'no-repeat',
          WebkitMaskImage: FADE_MASK,
          maskImage: FADE_MASK,
        }}
      >
        {/* Extra opacity gradient on the image's left edge */}
        <div
          className="absolute inset-y-0 left-0 w-1/2"
          style={{
            background:
              'linear-gradient(to right, rgba(255,255,255,0.85), transparent)',
          }}
        />
      </div>

      {/* Bottom fade: linear gradient, softer edge */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 bottom-0 h-32 sm:h-44"
        style={{
          zIndex: 2,
          background:
              'linear-gradient(to top, #f8fafc, transparent)',
        }}
      />

      {/* User profile, top right */}
      {showIdentity && (
        <div
          className="absolute right-4 top-3 flex items-center gap-2.5 rounded-full bg-white/85 px-3 py-1.5 shadow-sm ring-1 ring-white/70 backdrop-blur sm:right-10 sm:top-5"
          style={{ zIndex: 4 }}
        >
          <Avatar name={name} className="h-8 w-8 text-xs" />
          <div className="min-w-0 pr-1">
            <p
              className="max-w-[140px] truncate text-xs font-semibold"
              style={{ color: C.ink }}
            >
              {name}
            </p>
            <p className="text-[10px]" style={{ color: C.muted }}>
              {role}
            </p>
          </div>
        </div>
      )}

      {onThemeToggle && (
        <button
          type="button"
          onClick={onThemeToggle}
          aria-label="Changer le thème"
          className="banner-moon absolute grid h-9 w-9 cursor-pointer place-items-center rounded-full"
          style={{
            zIndex: 3,
            top: 18,
            right: 18,
            background: C.white,
            color: C.ink,
            border: 'none',
            boxShadow: '0 2px 8px rgba(80, 60, 160, 0.12)',
          }}
        >
          <MoonIcon />
        </button>
      )}

      {/* Content */}
      <div className="relative w-full sm:max-w-[52%]" style={{ zIndex: 3 }}>
        <h1
          className="font-bold leading-tight"
          style={{ margin: '0 0 8px', fontSize: 28, color: C.ink }}
        >
          Bonjour {firstName} <span className="inline-block">👋</span>
        </h1>

        <p
          className="leading-relaxed"
          style={{ margin: '0 0 20px', fontSize: 15, color: C.body }}
        >
          {subtitle}
        </p>

        {showSearch && (
          <div
            className="flex w-full items-center gap-2.5 rounded-full"
            style={{
              maxWidth: 400,
              padding: '6px 6px 6px 16px',
              background: C.white,
              color: C.muted,
              boxShadow: '0 2px 10px rgba(80, 60, 160, 0.08)',
            }}
          >
            <SearchIcon />
            <input
              type="text"
              value={value}
              onChange={handleSearchChange}
              onKeyDown={(event) => {
                if (event.key === 'Enter') handleSubmit()
              }}
              className="banner-input min-w-0 flex-1 outline-none"
              placeholder={searchPlaceholder}
              aria-label={searchPlaceholder}
              style={{
                border: 'none',
                background: 'transparent',
                fontSize: 14,
                color: C.ink,
              }}
            />
            <button
              type="button"
              onClick={handleSubmit}
              aria-label="Rechercher"
              className="banner-go grid h-9 w-9 shrink-0 cursor-pointer place-items-center rounded-full"
              style={{
                border: 'none',
                background: C.accent,
                color: C.white,
              }}
            >
              <ArrowIcon />
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
