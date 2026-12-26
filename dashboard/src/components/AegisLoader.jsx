import React from 'react';

const SIZES = {
  sm: { ring: 'w-11 h-11', logo: 'w-6 h-6 rounded-md', gap: 'gap-2', text: 'text-[10px]' },
  md: { ring: 'w-16 h-16', logo: 'w-9 h-9 rounded-lg', gap: 'gap-3', text: 'text-[11px]' },
  lg: { ring: 'w-24 h-24', logo: 'w-14 h-14 rounded-xl', gap: 'gap-3.5', text: 'text-xs' },
};

/**
 * Reusable AEGIS branded loader featuring a circling gradient ring
 * (#015C88 → #02C4A1 → #91E0F7) around /aegis-logo.png.
 */
export default function AegisLoader({
  label = 'Loading…',
  size = 'md',
  className = '',
  inline = false,
}) {
  const dim = SIZES[size] || SIZES.md;

  if (inline) {
    return (
      <span
        className={`inline-flex items-center gap-2.5 ${className}`}
        role="status"
        aria-live="polite"
      >
        <span className="relative inline-flex items-center justify-center w-6 h-6 flex-shrink-0">
          <span className="aegis-spin-ring absolute inset-0 rounded-full" />
          <img
            src="/aegis-logo.png"
            alt="AEGIS"
            className="w-3.5 h-3.5 rounded object-contain"
          />
        </span>
        {label && (
          <span className="font-mono text-[11px] uppercase tracking-[0.14em] text-brand-textMuted">
            {label}
          </span>
        )}
      </span>
    );
  }

  return (
    <div
      className={`flex flex-col items-center justify-center ${dim.gap} ${className}`}
      role="status"
      aria-live="polite"
    >
      <div className={`relative flex items-center justify-center ${dim.ring}`}>
        <div className="aegis-spin-ring absolute inset-0 rounded-full" />
        <img
          src="/aegis-logo.png"
          alt="AEGIS"
          className={`${dim.logo} object-contain drop-shadow-[0_0_12px_rgba(145,224,247,0.28)]`}
        />
      </div>
      {label && (
        <span
          className={`${dim.text} font-mono uppercase tracking-[0.16em] text-brand-textMuted`}
        >
          {label}
        </span>
      )}
    </div>
  );
}
