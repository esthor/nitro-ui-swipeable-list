import { processColor, registerView, viewPropsSetters, type ColorValue, type SharedViewProps } from 'nitro-ui-renderer'
import { TextShadowHost } from './TextShadowHost.nitro'

/** A text shadow, with the meaning a text shadow's color, offset and radius have. */
export interface TextShadowStyle {
  readonly color: ColorValue
  readonly offsetX: number
  readonly offsetY: number
  /** The blur radius, in points. */
  readonly radius: number
}

/** Props for {@linkcode TextShadow}. */
export type TextShadowProps = SharedViewProps & {
  /** The shadow its children cast. Keep the object stable between renders; a new one sets it again. */
  shadow: TextShadowStyle
}

declare module 'nitro-ui-renderer' {
  interface ViewDefinitionMap {
    TextShadowHost: { view: TextShadowHost; props: TextShadowProps }
  }
}

/** A view whose children cast a shadow that follows their glyphs. Wrap a `Text` in it. */
export const TextShadow = registerView('TextShadowHost', () => new TextShadowHost(), {
  ...viewPropsSetters,
  shadow: (view, shadow) => {
    view.setShadow(processColor(shadow.color), shadow.offsetX, shadow.offsetY, shadow.radius)
  },
})
