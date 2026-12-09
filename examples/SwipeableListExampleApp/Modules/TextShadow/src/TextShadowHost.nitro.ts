import { iOS } from 'nitro-core'
import type { View } from 'nitro-ui-renderer/hybrids'

export * from '#nitro/TextShadowHost'

/**
 * A view that casts a shadow from what its children draw, so a text child gets a shadow
 * that follows its glyphs, as a text shadow does.
 */
@iOS({ language: 'swift', implementation: { className: 'HybridTextShadowHost' } })
export declare class TextShadowHost extends View {
  public constructor()

  /**
   * Sets the shadow: its color as 0xRRGGBBAA, its offset in points, and its blur radius in
   * points, given the way a text shadow's radius is.
   */
  setShadow(color: number, offsetX: number, offsetY: number, radius: number): void
}
