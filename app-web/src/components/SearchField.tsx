import { Search } from 'lucide-react';

export function SearchField({ label, value, onChange, autoFocus }: {
  label: string; value: string; onChange: (value: string) => void; autoFocus?: boolean;
}) {
  return (
    <label className="search-field">
      <Search size={18} aria-hidden="true" />
      <input type="search" aria-label={label} placeholder={label} value={value} onChange={event => onChange(event.target.value)} autoFocus={autoFocus} />
    </label>
  );
}
