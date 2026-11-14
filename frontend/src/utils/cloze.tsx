import type { ReactNode } from "react";

/**
 * Rendering for a gap-fill sentence.
 *
 * The sentence arrives as one string with a marker where the word was removed.
 * Splitting on the marker is what lets the blank be styled like a blank instead
 * of a row of underscores running through prose. Both the vocabulary screen and
 * the adaptive session show the same exercise, so the two must not drift into
 * two slightly different blanks.
 */

/** The sentence with a visible blank where the word was removed. */
export function renderGap(sentence: string, gap: string): ReactNode[] {
  const parts = sentence.split(gap);
  return parts.flatMap((part, index) =>
    index === 0
      ? [part]
      : [
          <span key={`gap-${index}`} className="vocab-cloze__blank" aria-label="hueco">
            &nbsp;
          </span>,
          part,
        ],
  );
}

/** The same sentence after answering, with the right word filling the gap. */
export function renderFilled(
  sentence: string,
  answer?: string,
  gap = "___",
): ReactNode[] {
  const parts = sentence.split(gap);
  return parts.flatMap((part, index) =>
    index === 0
      ? [part]
      : [
          <strong key={`filled-${index}`} className="vocab-cloze__filled">
            {answer ?? gap}
          </strong>,
          part,
        ],
  );
}
