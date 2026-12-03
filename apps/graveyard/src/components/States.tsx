import type { ReactNode } from "react";

export const FOCUS = "focus:outline-none focus-visible:ring-2 focus-visible:ring-candle-400";
export const BUTTON = `rounded border border-candle-500 px-4 py-2 text-candle-400 hover:bg-night-700 disabled:opacity-50 ${FOCUS}`;

/** Loading: a polite status message. Screen readers announce it without stealing focus. */
export function LoadingState({ testId, children }: { testId: string; children: ReactNode }) {
  return (
    <p role="status" data-testid={testId} className="text-bone-300">
      {children}
    </p>
  );
}

/** Error: an assertive alert, with a retry button when the caller can retry. */
export function ErrorState({
  testId,
  message,
  hint,
  onRetry,
}: {
  testId: string;
  message: string;
  hint?: string;
  onRetry?: () => void;
}) {
  return (
    <div role="alert" data-testid={testId} className="space-y-3 rounded border border-blood-500 p-4">
      <p className="text-blood-400">
        {message}.{hint ? ` ${hint}` : ""}
      </p>
      {onRetry && (
        <button type="button" className={BUTTON} onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Empty: says what is missing and what to do about it. */
export function EmptyState({ testId, title, children }: { testId: string; title: string; children?: ReactNode }) {
  return (
    <section data-testid={testId} className="rounded border border-dashed border-bone-500 p-6 text-center">
      <h2 className="font-display text-xl text-bone-100">{title}</h2>
      {children && <div className="mt-2 text-bone-300">{children}</div>}
    </section>
  );
}
