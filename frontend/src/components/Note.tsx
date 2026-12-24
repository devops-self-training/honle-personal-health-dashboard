export type Message = { text: string; error?: boolean };

/** Result of an action. Errors look different from success, and both are announced. */
export function Note({ message }: { message: Message | null }) {
  // The live region stays mounted: screen readers can miss one that appears together with its text.
  return <div aria-live="polite">{message && <p className={`state ${message.error ? "error" : "ok"}`}>{message.text}</p>}</div>;
}
