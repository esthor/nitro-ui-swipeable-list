import { iOS } from 'nitro-core'
import type { View } from 'nitro-ui-renderer/hybrids'
import type { SwipePhase } from './SwipePhase'

export * from '#nitro/SwipeableRowHost'

/**
 * A row that recognizes horizontal swipes and slides one of its children, the foreground.
 *
 * Touch tracking, the slide and its animations run natively. JavaScript decides when a
 * swipe starts and where the foreground goes, synchronously, inside the touch event.
 */
@iOS({ language: 'swift', implementation: { className: 'HybridSwipeableRowHost' } })
export declare class SwipeableRowHost extends View {
  public constructor()

  /** Whether the app lays out right to left. */
  readonly isRTL: boolean

  /** Sets the child that slides. Pass `undefined` to detach it. */
  setForeground(view: View | undefined): void

  /**
   * Starts recognizing swipes on this row.
   *
   * `shouldBegin` is asked on every touch move until it returns `true`, with the distance
   * the touch has moved since it went down, in points. `onSwipe` then reports every move
   * and the end of the touch, with the same distances and the horizontal velocity of the
   * last move, in points per millisecond.
   */
  setSwipeHandlers(
    shouldBegin: (dx: number, dy: number) => boolean,
    onSwipe: (phase: SwipePhase, dx: number, dy: number, vx: number) => void,
  ): void

  /** Stops recognizing swipes and releases the handlers. */
  clearSwipeHandlers(): void

  /** The foreground's horizontal offset, in points, including any animation in flight. */
  readonly foregroundLeft: number

  /** Moves the foreground to a horizontal offset, in points, stopping any animation without calling its `onEnd`. */
  setForegroundLeft(left: number): void

  /**
   * Animates the foreground from where it is to `to`, in points.
   *
   * `frames` holds the eased progress, from 0 to 1, sampled every 1/60 of a second; the
   * animation plays them in order, interpolating linearly between them. `onEnd` runs once
   * when the animation ends on its own. Stopping or replacing the animation drops it.
   */
  animateForeground(to: number, frames: number[], onEnd: () => void): void

  /** Stops any animation where it is, without calling its `onEnd`, and returns the foreground's offset. */
  stopForegroundAnimation(): number

  /** Turns scrolling of the nearest enclosing scroll view on or off. */
  setEnclosingScrollEnabled(enabled: boolean): void

  /** Calls `onScroll` whenever the nearest enclosing scroll view scrolls. Pass `undefined` to stop. */
  setOnEnclosingScroll(onScroll: (() => void) | undefined): void
}
