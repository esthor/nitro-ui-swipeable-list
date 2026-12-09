import { registerView, viewPropsSetters, type SharedViewProps } from 'nitro-ui-renderer'
import { SwipeableRowHost } from './specs/SwipeableRowHost.nitro'

declare module 'nitro-ui-renderer' {
  interface ViewDefinitionMap {
    SwipeableRowHost: { view: SwipeableRowHost; props: SharedViewProps }
  }
}

/** The native view that recognizes a row's swipes and slides its foreground. */
export const SwipeableRowHostView = registerView('SwipeableRowHost', () => new SwipeableRowHost(), {
  ...viewPropsSetters,
})
