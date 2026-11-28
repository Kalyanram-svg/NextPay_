// NextPay mark: a payment card with a forward arrow ("next payment"). Fixed brand colours in every theme.
export default function NextPayLogo({ className = "h-8 w-8", title = "NextPay" }) {
  return (
    <svg viewBox="0 0 32 32" className={className} role="img" aria-label={title}>
      <defs>
        <linearGradient id="np-logo-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#1D4ED8" />
          <stop offset="1" stopColor="#3B82F6" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="8" fill="url(#np-logo-bg)" />
      <rect x="6" y="9" width="16" height="12" rx="2.5" fill="none" stroke="#FFFFFF" strokeWidth="1.8" />
      <rect x="6" y="12.2" width="16" height="2.2" fill="#FFFFFF" />
      <path d="M20.5 16.5h6m-2.4-2.6 2.6 2.6-2.6 2.6" fill="none" stroke="#BFDBFE" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
