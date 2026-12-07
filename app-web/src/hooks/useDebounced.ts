import { useEffect, useState } from 'react';

export function useDebounced(value: string) {
  const [query, setQuery] = useState(value);
  useEffect(() => {
    const timeout = window.setTimeout(() => setQuery(value), 220);
    return () => window.clearTimeout(timeout);
  }, [value]);
  return query;
}
