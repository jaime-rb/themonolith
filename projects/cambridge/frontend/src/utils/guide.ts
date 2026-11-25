import type { GuideBlock, GuideListing } from "../types";

/**
 * Guide order helpers.
 *
 * The syllabus is a flat list of blocks that the guide groups into categories,
 * and the order in which the guide writes them *is* the course. Two screens
 * need that order: the lessons list ("what comes next") and the practice screen
 * ("continue with the next lesson"). Keeping it in one place means the
 * continuation card and the post-exercise button can never disagree.
 */

/** A block plus the category that owns it; the block itself does not carry it. */
export interface OrderedGuideBlock extends GuideBlock {
  category: string;
}

/** Every block of the listing, flattened in the order the guide teaches them. */
export function orderedGuideBlocks(
  guide: GuideListing | null | undefined,
): OrderedGuideBlock[] {
  return (
    guide?.sections.flatMap((section) =>
      section.categories.flatMap((category) =>
        category.blocks.map((block) => ({ ...block, category: category.name })),
      ),
    ) ?? []
  );
}

export interface GuideNeighbours {
  previous: OrderedGuideBlock | null;
  next: OrderedGuideBlock | null;
  /** 1-based position inside the level; 0 when the block is not listed. */
  position: number;
  total: number;
}

/**
 * The blocks on either side of `slug` inside one level.
 *
 * Only the same level is considered: the syllabus is per level, and jumping from
 * the last B1 block into A2 would look like progress when it is a step
 * backwards. The list is filtered by the level key, because Norwegian keys
 * contain a colon (`NO:B1`) and a naive split would be wrong.
 */
export function guideNeighbours(
  blocks: OrderedGuideBlock[],
  level: string,
  slug: string,
): GuideNeighbours {
  const levelBlocks = blocks.filter((block) => block.level === level);
  const index = levelBlocks.findIndex((block) => block.slug === slug);
  if (index === -1) {
    return { previous: null, next: null, position: 0, total: levelBlocks.length };
  }
  return {
    previous: levelBlocks[index - 1] ?? null,
    next: levelBlocks[index + 1] ?? null,
    position: index + 1,
    total: levelBlocks.length,
  };
}
