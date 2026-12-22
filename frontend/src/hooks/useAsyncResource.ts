import { useEffect, useRef, useState } from 'react';

export interface AsyncState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

/**
 * Race-condition-safe async resource hook with automatic AbortController cancellation.
 */
export function useAsyncResource<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: ReadonlyArray<unknown>,
  enabled = true,
): AsyncState<T> {
  const [state, setState] = useState<AsyncState<T>>({
    data: null,
    loading: enabled,
    error: null,
  });
  const reqIdRef = useRef(0);

  useEffect(() => {
    if (!enabled) {
      setState({ data: null, loading: false, error: null });
      return;
    }

    const controller = new AbortController();
    const currentId = ++reqIdRef.current;
    setState((prev) => ({ data: prev.data, loading: true, error: null }));

    loader(controller.signal)
      .then((res) => {
        if (currentId === reqIdRef.current && !controller.signal.aborted) {
          setState({ data: res, loading: false, error: null });
        }
      })
      .catch((err: unknown) => {
        if ((err as Error)?.name === 'AbortError') return;
        if (currentId === reqIdRef.current) {
          const message = err instanceof Error ? err.message : 'Failed to load analytical data.';
          setState({ data: null, loading: false, error: message });
        }
      });

    return () => {
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled]);

  return state;
}
