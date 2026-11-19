import { DEFAULT_LAYOUT } from "@/components/builtinCards"
import { fetchLayout, saveLayout, type LayoutCard } from "@/lib/api"

// Appends a card to the stored main-dashboard layout from outside the
// dashboard's edit mode. A user who never customised the layout has none
// stored, so the card lands after the default cards.
export async function appendLayoutCard(card: LayoutCard): Promise<void> {
  const { cards } = await fetchLayout()
  await saveLayout([...(cards ?? DEFAULT_LAYOUT), card])
}
